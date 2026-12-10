// SPDX-License-Identifier: Apache-2.0
// Offline: node --test test_checks.ts
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import type { IncomingMessage } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { Readable } from "node:stream";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { BACKGROUND_CONTEXT as context } from "@earendil-works/chord/context";
import { createModels } from "@earendil-works/pi-ai/models";
import { fauxAssistantMessage, fauxProvider, fauxToolCall } from "@earendil-works/pi-ai/providers/faux";
import { createRegistry, Harness } from "@earendil-works/pi-durable";
import { openNodeSqliteStorage } from "@earendil-works/pi-durable/storage/sqlite/node";
import { Approvals, approvalDecisionHandler, approvalView, syncCheckReview } from "./approvals.ts";
import { CheckRuns, checksExtension } from "./checks.ts";
import { CaseTrail } from "./trail.ts";

test("an unavailable locked check opens both human cards without making a pass; review cannot change that", async () => {
	const tmp = await mkdtemp(join(tmpdir(), "bode-checks-"));
	const registry = createRegistry();
	const pipeline = fileURLToPath(new URL("./pipeline.py", import.meta.url));
	registry.install(checksExtension(async () => JSON.parse(execFileSync("python3", ["-B", pipeline, "check_meaning"], { encoding: "utf8" }))));
	const faux = fauxProvider();
	const models = createModels();
	models.setProvider(faux.provider);
	const tool = () => fauxAssistantMessage(fauxToolCall("check_meaning", {}), { stopReason: "toolUse" });
	faux.setResponses([tool(), fauxAssistantMessage("Needs review."), tool(), fauxAssistantMessage("Still needs review.")]);
	const open = async () => Harness.open(await openNodeSqliteStorage(join(tmp, "harness.sqlite")), { models, registry }, context);
	try {
		const harness = await open();
		let caseId: string;
		try {
			const root = await harness.root(context, { agent: { model: { provider: "faux", modelId: "faux-1" } } });
			for (let i = 0; i < 2; i++) await (await root.submit({ type: "input", content: "Check the fixed proof." }, context)).wait(context);
			const view = approvalView(await harness.snapshot(Approvals, context));
			assert.equal(view.requests.length, 1);
			const [card] = view.requests;
			caseId = card.case;
			assert("purpose" in card && card.purpose === "meaning_check");
			assert.equal(card.check_status, "unavailable");
			assert.equal(card.attempts, 0);
			const { check_status: _oldStatus, attempts: _oldAttempts, current: _current, ...oldCard } = card;
			const [legacy] = approvalView({ requests: [oldCard] }).requests;
			assert(!Object.hasOwn(legacy, "check_status") && !Object.hasOwn(legacy, "attempts"));
			assert.deepEqual(card.decisions, { ambtenaar: null, jurist: null });
			assert.equal(card.render_eligible, false);
			const before = await harness.snapshot(CheckRuns, caseId, context);
			assert.equal(before?.records.length, 2);
			assert(before?.records.every((run) => run.review_request_id === card.id && run.version_sha256 === card.version_sha256
				&& run.status === "unavailable" && run.attempts === 0 && !run.render_eligible));
			assert.deepEqual(before.records[0].source, card.source);
			const origin = "http://127.0.0.1:8770";
			const handler = approvalDecisionHandler(origin, (write) => root.commit(write, context));
			async function approve(role: string) {
				const req = Object.assign(Readable.from([JSON.stringify({ request_id: card.id, version_sha256: card.version_sha256, decision: "approve", role })]), {
					url: "/api/approvals/decision", method: "POST", headers: { origin, "content-type": "application/json" },
				});
				return handler(req as unknown as IncomingMessage);
			}
			assert.equal((await approve("ambtenaar"))?.status, 200);
			assert.equal((await approve("jurist"))?.status, 200);
			assert.deepEqual(await harness.snapshot(CheckRuns, caseId, context), before);
			const after = approvalView(await harness.snapshot(Approvals, context)).requests[0];
			assert.equal(after.render_eligible, false);
			assert.equal(after.decisions.ambtenaar?.decision, "approve");
			assert.equal(after.decisions.jurist?.decision, "approve");
			await root.commit((tx) => syncCheckReview(tx, { ...card, version_sha256: "f".repeat(64), status: "pass", attempts: 1 }), context);
			assert.equal((await approve("jurist"))?.status, 409);
		} finally {
			await harness.close(context);
		}
		const reopened = await open();
		try {
			const [card] = approvalView(await reopened.snapshot(Approvals, context)).requests;
			assert("purpose" in card && card.purpose === "meaning_check");
			assert.deepEqual([card.check_status, card.attempts], ["unavailable", 0]);
			assert.equal((await reopened.snapshot(CheckRuns, caseId, context))?.records.length, 2);
			const events = (await reopened.snapshot(CaseTrail, caseId, context))?.events;
			assert.equal(events?.length, 4);
			assert.deepEqual(events?.filter((e) => e.kind === "system" && e.action === "meaning_check").map((e) => e.check_status), ["unavailable", "unavailable"]);
		} finally {
			await reopened.close(context);
		}
	} finally {
		await rm(tmp, { recursive: true, force: true });
	}
});
