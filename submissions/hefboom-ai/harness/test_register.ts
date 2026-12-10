// SPDX-License-Identifier: Apache-2.0
// Offline 1.8.0 test: node --test test_register.ts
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
import { registerExtension } from "./register.ts";

test("the register extension calls only the two fixed pipeline commands and records their results", async () => {
	const tmp = await mkdtemp(join(tmpdir(), "bode-register-"));
	const registry = createRegistry();
	const names = ["check_registration", "draft_owner_signal"];
	const calls: string[] = [];
	const pipeline = fileURLToPath(new URL("./pipeline.py", import.meta.url));
	registry.install(registerExtension(async (command) => {
		calls.push(command);
		return JSON.parse(execFileSync("python3", ["-B", pipeline, command], { encoding: "utf8" }));
	}));
	const models = createModels();
	const faux = fauxProvider();
	models.setProvider(faux.provider);
	faux.setResponses([
		fauxAssistantMessage(names.map((name) => fauxToolCall(name, {}, { id: name })), { stopReason: "toolUse" }),
		fauxAssistantMessage("Done."),
	]);
	const open = async () => Harness.open(await openNodeSqliteStorage(join(tmp, "harness.sqlite")), { models, registry }, context);
	try {
		const harness = await open();
		try {
			const root = await harness.root(context, { agent: { model: { provider: "faux", modelId: "faux-1" } } });
			assert.deepEqual((await root.agent(context)).tools.map((tool) => tool.name).sort(), [...names].sort());
			const turn = await root.submit({ type: "input", content: "Check the local registration and show the unsent draft." }, context);
			assert.equal((await turn.wait(context)).status, "done");
		} finally {
			await harness.close(context);
		}
		const reopened = await open();
		try {
			const root = await reopened.root(context);
			const page = await root.entries({}, 20, undefined, context);
			const results = page.items.flatMap((entry) => entry.model ?? []).filter((msg) => msg.role === "toolResult");
			assert.equal(results.length, 2);
			for (const result of results) assert.notEqual(result.isError, true);
			const output = Object.fromEntries(results.map((result) => [result.toolCallId, JSON.parse(result.content[0].text)]));
			assert.equal(output.check_registration.finding.status, "ontbreekt");
			assert.equal(output.draft_owner_signal.sent, false);
			assert.match(output.draft_owner_signal.draft, /^CONCEPT — NIET VERSTUURD/);
			assert.deepEqual(output.draft_owner_signal.provenance, output.check_registration.provenance);
			assert.deepEqual(calls.sort(), [...names].sort());
		} finally {
			await reopened.close(context);
		}
	} finally {
		await rm(tmp, { recursive: true, force: true });
	}
});
