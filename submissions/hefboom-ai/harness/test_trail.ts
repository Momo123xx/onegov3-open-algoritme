// SPDX-License-Identifier: Apache-2.0
// Offline: node --test test_trail.ts
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { BACKGROUND_CONTEXT as context } from "@earendil-works/chord/context";
import { createModels } from "@earendil-works/pi-ai/models";
import { fauxAssistantMessage, fauxProvider, fauxToolCall } from "@earendil-works/pi-ai/providers/faux";
import { createRegistry, Harness } from "@earendil-works/pi-durable";
import { openNodeSqliteStorage } from "@earendil-works/pi-durable/storage/sqlite/node";
import { appendTrailEvent, CaseTrail, recordLetterAction, trailExtension, trailRoute, type HumanTrailEvent } from "./trail.ts";

test("case trail persists actual appends, separates historical inputs, and exposes only a read tool", async () => {
	const tmp = await mkdtemp(join(tmpdir(), "bode-trail-"));
	const pipelinePath = fileURLToPath(new URL("./pipeline.py", import.meta.url));
	const pipeline = (command: string, caseId: string) => JSON.parse(execFileSync("python3", [
		"-B", pipelinePath, command, caseId, tmp,
	], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] }));
	const readInput = async (caseId: string) => pipeline("read_trail", caseId);
	const registry = createRegistry();
	registry.install(trailExtension(readInput));
	const faux = fauxProvider();
	const models = createModels();
	models.setProvider(faux.provider);
	const query = (caseId: string, id: string) => fauxAssistantMessage(fauxToolCall("read_trail", { case: caseId }, { id }), { stopReason: "toolUse" });
	faux.setResponses([query("bert", "before"), fauxAssistantMessage("Read."),
		query("bert", "after"), fauxAssistantMessage("Read."), query("mees", "mees"), fauxAssistantMessage("Read.")]);
	const open = async () => Harness.open(await openNodeSqliteStorage(join(tmp, "harness.sqlite")), { models, registry }, context);
	try {
		pipeline("make", "bert"); // A replay artifact alone is not a recorded action.
		const expected = await readInput("bert");
		const hostDecision: HumanTrailEvent = { id: "human:fixture-host-test", kind: "human_decision", recorded_at_ms: 2,
			request_id: "fixture-host-test", version_sha256: "a".repeat(64), role: "jurist", decision: "reject" };
		const harness = await open();
		try {
			const root = await harness.root(context, { agent: { model: { provider: "faux", modelId: "faux-1" } } });
			assert.deepEqual((await root.agent(context)).tools.map((tool) => tool.name), ["read_trail"]);
			await (await root.submit({ type: "input", content: "Read Bert before any actions are recorded." }, context)).wait(context);
			for (let repeat = 0; repeat < 2; repeat++) {
				await root.commit(async (tx) => {
					await recordLetterAction(tx, expected, "test-task", 1, true);
					await appendTrailEvent(tx, "bert", hostDecision);
				}, context);
			}
		} finally {
			await harness.close(context);
		}
		const reopened = await open();
		try {
			const root = await reopened.root(context);
			for (const content of ["Read Bert's trail.", "Read Mees's trail."]) {
				await (await root.submit({ type: "input", content }, context)).wait(context);
			}
			const page = await root.entries({}, 50, undefined, context);
			const results = page.items.flatMap((entry) => entry.model ?? []).filter((msg) => msg.role === "toolResult");
			assert.equal(results.length, 3);
			for (const result of results) assert.notEqual(result.isError, true);
			const output = Object.fromEntries(results.map((result) => [result.toolCallId, JSON.parse(result.content[0].text)]));
			assert.equal(output.before.fixture_decision.kind, "fictional_municipal_notice");
			assert.deepEqual(output.before.human_decisions, []);
			assert.deepEqual(output.before.system_actions, []);
			assert.deepEqual(output.after.human_decisions, [hostDecision]);
			assert.equal(output.after.system_actions.length, 1);
			assert.equal(output.after.system_actions[0].audit_sha256, expected.input.artifacts.audit.sha256);
			assert.equal(output.mees.status, "not_produced");
			assert.deepEqual(output.mees.system_actions, []);
			const stored = await reopened.snapshot(CaseTrail, "bert", context);
			assert.equal(stored?.events.length, 2);
			const route = trailRoute((key) => ["bert", "mees"].includes(key), readInput,
				async (key) => (await reopened.snapshot(CaseTrail, key, context))?.events);
			assert.deepEqual(await route("GET", "/api/trail?case=bert"), { status: 200, body: output.after });
			assert.deepEqual(await route("GET", "/api/trail?case=mees"), { status: 200, body: output.mees });
			assert.equal((await route("GET", "/api/trail?case=../bert"))?.status, 404);
			assert.equal((await route("GET", "/api/trail?case=bert&case=mees"))?.status, 400);
			assert.equal((await route("POST", "/api/trail?case=bert"))?.status, 405);
			assert.deepEqual(await reopened.snapshot(CaseTrail, "bert", context), stored);
			assert.equal(await reopened.snapshot(CaseTrail, "mees", context), undefined);
		} finally {
			await reopened.close(context);
		}
	} finally {
		await rm(tmp, { recursive: true, force: true });
	}
});
