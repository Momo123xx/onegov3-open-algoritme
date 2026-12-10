// SPDX-License-Identifier: Apache-2.0
// Offline: node --test test_approvals.ts
import assert from "node:assert/strict";
import { mkdtemp, rm } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { BACKGROUND_CONTEXT as context } from "@earendil-works/chord/context";
import { createModels } from "@earendil-works/pi-ai/models";
import { fauxAssistantMessage, fauxProvider, fauxToolCall } from "@earendil-works/pi-ai/providers/faux";
import { createRegistry, Harness } from "@earendil-works/pi-durable";
import { openNodeSqliteStorage } from "@earendil-works/pi-durable/storage/sqlite/node";
import { Approvals, approvalDecisionHandler, approvalView, approvalsExtension } from "./approvals.ts";
import { CaseTrail } from "./trail.ts";

for (const second of ["approve", "reject"] as const) {
	test(`approvals are durable, exact-version and demo only (second role: ${second})`, async () => {
		const tmp = await mkdtemp(join(tmpdir(), "bode-approvals-"));
		const registry = createRegistry();
		registry.install(approvalsExtension());
		const models = createModels();
		const faux = fauxProvider();
		models.setProvider(faux.provider);
		const plan = (tool: string) => fauxAssistantMessage(fauxToolCall(tool, {}), { stopReason: "toolUse" });
		faux.setResponses([plan("request_approval"), fauxAssistantMessage("Requested."),
			plan("request_approval"), fauxAssistantMessage("Requested."), plan("read_approval"), fauxAssistantMessage("Read.")]);
		const open = async () => Harness.open(await openNodeSqliteStorage(join(tmp, "harness.sqlite")), { models, registry }, context);
		try {
			const harness = await open();
			try {
				const root = await harness.root(context, { agent: { model: { provider: "faux", modelId: "faux-1" } } });
				assert.deepEqual((await root.agent(context)).tools.map((tool) => tool.name).sort(), ["read_approval", "request_approval"]);
				for (let i = 0; i < 2; i++) await (await root.submit({ type: "input", content: "Request the example." }, context)).wait(context);
				const view = approvalView(await harness.snapshot(Approvals, context));
				assert.equal(view.requests.length, 1);
				const card = view.requests[0];
				assert.deepEqual(card.decisions, { ambtenaar: null, jurist: null });
				const decide = { request_id: card.id, version_sha256: card.version_sha256, decision: "approve" };
				let origin: string;
				const server = createServer(async (req, res) => {
					const result = await approvalDecisionHandler(origin, (change) => root.commit(change, context), () => 42)(req);
					res.writeHead(result?.status ?? 404, { "Content-Type": "application/json" });
					res.end(JSON.stringify(result?.payload ?? {}));
				});
				await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
				const address = server.address();
				assert(address && typeof address !== "string");
				origin = `http://127.0.0.1:${address.port}`;
				try {
					async function post(data: unknown, originHeader = origin) {
						const response = await fetch(`${origin}/api/approvals/decision`, { method: "POST",
							headers: { Origin: originHeader, "Content-Type": "application/json" },
							body: JSON.stringify(data) });
						return { status: response.status, ...await response.json() };
					}
					const ambtenaar = { ...decide, role: "ambtenaar" }, jurist = { ...decide, role: "jurist" };
					assert.equal((await post(decide)).status, 400);
					assert.equal((await post(jurist, "http://other.invalid")).status, 403);
					assert.equal((await post({ ...decide, role: "burger" })).status, 400);
					assert.equal((await post({ ...ambtenaar, version_sha256: "a".repeat(64) })).status, 409);
					assert.equal(await harness.snapshot(CaseTrail, "mees", context), undefined);
					const first = await post(ambtenaar);
					assert.equal(first.status, 200);
					assert.equal(first.request.decisions.jurist, null);
					assert.deepEqual(await post(ambtenaar), first);
					assert.equal((await post({ ...ambtenaar, decision: "reject" })).status, 409);
					const last = await post({ ...jurist, decision: second });
					assert.equal(last.status, 200);
					assert.equal(last.request.decisions.jurist.decision, second);
					assert.equal(last.request.render_eligible, false);
				} finally {
					await new Promise<void>((resolve, reject) => server.close((err) => err ? reject(err) : resolve()));
				}
			} finally {
				await harness.close(context);
			}
			const reopened = await open();
			try {
				const root = await reopened.root(context);
				await (await root.submit({ type: "input", content: "Read decisions." }, context)).wait(context);
				const state = approvalView(await reopened.snapshot(Approvals, context));
				const card = state.requests[0];
				assert.equal(card.decisions.ambtenaar?.decision, "approve");
				assert.equal(card.decisions.jurist?.decision, second);
				const events = (await reopened.snapshot(CaseTrail, "mees", context))?.events;
				assert.equal(events?.length, 2);
				assert(events?.every((event) => event.kind === "human_decision" && event.version_sha256 === card.version_sha256 && event.demo_only));
				assert.deepEqual(events?.map((event) => event.kind === "human_decision" && event.role), ["ambtenaar", "jurist"]);
				assert.equal(await reopened.snapshot(CaseTrail, "bert", context), undefined);
			} finally {
				await reopened.close(context);
			}
		} finally {
			await rm(tmp, { recursive: true, force: true });
		}
	});
}
