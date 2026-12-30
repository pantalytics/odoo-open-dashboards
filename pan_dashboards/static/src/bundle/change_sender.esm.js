// Copyright 2026 Pantalytics
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import {
    ConnectionLostError,
    RPCError,
    RequestEntityTooLargeError,
} from "@web/core/network/rpc";
import {_t} from "@web/core/l10n/translation";

const CHANGES = new Set(["REMOTE_REVISION", "REVISION_UNDONE", "REVISION_REDONE"]);
const RETRY = 3000;
const NO_ANSWER = 20000;
const SIGNED_OUT = "odoo.http.SessionExpiredException";
// The database was busy or going down: the next time it may work.
const BUSY =
    /^psycopg2\.(OperationalError|InterfaceError|pool\.PoolError|errors\.(SerializationFailure|DeadlockDetected|LockNotAvailable|AdminShutdown|CannotConnectNow))$/;

class NoAnswerError extends Error {}

/** The answer, or an error when it takes so long that the connection is dead. */
function answered(request) {
    let timer = 0;
    const late = new Promise((resolve, reject) => {
        timer = setTimeout(() => reject(new NoAnswerError()), NO_ANSWER);
    });
    return Promise.race([request, late]).finally(() => clearTimeout(timer));
}

/**
 * Sends the changes of one editor until the server has them.
 *
 * The session of the engine keeps the changes that wait and sends the first. It
 * goes on when that one comes back, and has no answer to one that does not. So:
 *
 * - The server cannot be reached: the change is sent again until it can.
 * - The server did not take it, because it does not follow the last one: what this
 *   editor missed is fetched. The engine puts its own changes after that and sends
 *   them. When the change itself is among it, only the answer had been lost.
 * - The server refuses (no access, signed out): it is not sent again until the
 *   user says so.
 */
export class ChangeSender {
    constructor(session, {orm, model, resId, notifications}) {
        Object.assign(this, {session, orm, model, resId, notifications});
        this.running = 0;
        this.failures = 0;
        this.problem = null;
        const transport = session.transportService;
        const send = transport.sendMessage.bind(transport);
        transport.sendMessage = (message) =>
            CHANGES.has(message.type)
                ? this.sendChange(send, message)
                : this.sendOther(send, message);
        session.on("unexpected-revision-id", this, () => this.catchUp());
        session.on("collaborative-event-received", this, () => this.settle());
        // Whoever closed the message and types on, sees it again.
        session.on("new-local-state-update", this, () => this.show());
    }

    get isWaiting() {
        return !this.session.isFullySynchronized();
    }

    close() {
        this.isClosed = true;
        clearTimeout(this.timer);
        this.session.off("unexpected-revision-id", this);
        this.session.off("collaborative-event-received", this);
        this.session.off("new-local-state-update", this);
        this.hide();
    }

    async sendOther(send, message) {
        if (this.isClosed) {
            return;
        }
        try {
            await answered(send(message));
        } catch (error) {
            // With changes waiting, there is a message already.
            if (!this.isWaiting) {
                throw error;
            }
        }
    }

    async sendChange(send, message) {
        if (this.isClosed || this.problem?.isFinal) {
            return;
        }
        clearTimeout(this.timer);
        this.running++;
        try {
            await answered(send(message));
        } catch (error) {
            this.fail(error);
            return;
        } finally {
            this.running--;
        }
        const {pendingMessages} = this.session;
        if (pendingMessages.some((m) => m.nextRevisionId === message.nextRevisionId)) {
            await this.catchUp();
        }
    }

    /** Sends what waits now, not after the next pause. */
    sendNow() {
        if (this.isWaiting && !this.running && !this.isClosed) {
            this.session.sendPendingMessage();
        }
    }

    sendLater() {
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.sendNow(), RETRY);
    }

    /** Waits until all is stored, or it is clear that it is not. */
    async flush(time) {
        const end = Date.now() + time;
        const {failures} = this;
        if (this.problem) {
            this.sendNow();
        }
        while (this.isWaiting && !this.problem?.isFinal) {
            if (this.failures > failures || Date.now() > end) {
                break;
            }
            await new Promise((resolve) => setTimeout(resolve, 50));
        }
        return !this.isWaiting;
    }

    catchUp() {
        if (!this.isClosed && !this.problem?.isFinal) {
            this.catching ||= this._catchUp().finally(() => (this.catching = null));
        }
        return this.catching;
    }

    async _catchUp() {
        let missed = [];
        this.running++;
        try {
            missed = await answered(
                this.orm.call(this.model, "pan_changes_since", [
                    [this.resId],
                    this.session.getRevisionId(),
                ])
            );
        } catch (error) {
            // Nothing of this editor waits: the next change of anybody tries again.
            if (this.isWaiting) {
                this.fail(error);
            }
            return;
        } finally {
            this.running--;
        }
        if (this.isClosed) {
            return;
        }
        if (missed === false) {
            this.tell({
                isFinal: true,
                text: _t(
                    "The content of this spreadsheet was replaced. What you type here is not stored. Copy what you need and open the spreadsheet again."
                ),
            });
            return;
        }
        for (const message of missed) {
            this.session.onMessageReceived(message);
        }
        if (this.isWaiting && !this.running) {
            this.sendLater();
        }
    }

    fail(error) {
        if (this.isClosed) {
            return;
        }
        this.failures++;
        if (
            error instanceof ConnectionLostError ||
            error instanceof NoAnswerError ||
            BUSY.test(error.exceptionName)
        ) {
            this.tell({
                text: _t(
                    "No connection to the server. Your last changes are not stored yet: keep this page open. They are sent again every few seconds."
                ),
            });
            this.sendLater();
            return;
        }
        let text = _t("This change is too large for the server.");
        if (error instanceof RPCError) {
            text =
                error.exceptionName === SIGNED_OUT
                    ? _t(
                          "You are signed out, so your last changes are not stored. Keep this page open, sign in in another tab, then choose Try again here."
                      )
                    : _t(
                          "The server does not take your changes, so the last ones are not stored. It says: %s",
                          error.data?.message || error.message
                      );
        } else if (!(error instanceof RequestEntityTooLargeError)) {
            throw error;
        }
        const name = _t("Try again");
        const onClick = () => this.tryAgain();
        this.tell({isFinal: true, text, buttons: [{name, primary: true, onClick}]});
    }

    tryAgain() {
        this.hide();
        this.problem = null;
        this.sendNow();
    }

    settle() {
        if (this.problem && !this.problem.isFinal && !this.isWaiting) {
            this.hide();
            this.problem = null;
            const text = _t("Connected again. Your changes are stored.");
            this.notifications.add(text, {type: "success"});
        }
    }

    tell(problem) {
        if (this.problem?.text !== problem.text) {
            this.hide();
        }
        this.problem = problem;
        this.show();
    }

    show() {
        if (this.problem && !this.hideMessage) {
            const {text, isFinal, buttons = []} = this.problem;
            this.hideMessage = this.notifications.add(text, {
                type: isFinal ? "danger" : "warning",
                sticky: true,
                buttons,
                onClose: () => (this.hideMessage = null),
            });
        }
    }

    hide() {
        this.hideMessage?.();
    }
}
