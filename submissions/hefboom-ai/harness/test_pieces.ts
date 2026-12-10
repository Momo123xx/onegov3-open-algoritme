// SPDX-License-Identifier: Apache-2.0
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
import { Approvals, approvalDecisionHandler, approvalView } from "./approvals.ts";
import { Pieces, piecesExtension, pieceView, readApprovedPiece } from "./pieces.ts";
import { piecePreviewRoute } from "./piece_preview.ts";
import { printLocalPdf } from "./local_pdf.ts";
import { CaseTrail, trailExtension, trailRoute } from "./trail.ts";

test("Nathan executes source and citation tests and opens previews only after approved deterministic tests and two exact-revision decisions", async () => {
	const file = fileURLToPath(new URL("./pipeline.py", import.meta.url));
	const run = (...args: string[]) => JSON.parse(execFileSync("python3", ["-B", file, ...args], { encoding: "utf8" }));
	const source = run("piece_source");
	assert.equal(source.review_sample_classification, "source_review_only");
	assert.equal(source.source.catalog["nathan-recorded-indicator"].split("#")[1], "L61-L63");
	const folder = await mkdtemp(join(tmpdir(), "bode-pieces-"));
	const registry = createRegistry();
	const readTrail = async (key: string) => run("read_trail", key, folder);
	registry.install(trailExtension(readTrail));
	let loaded = source;
	registry.install(piecesExtension(async () => {
		if (!loaded) throw new Error("source missing");
		return loaded;
	}));
	const faux = fauxProvider();
	const models = createModels();
	models.setProvider(faux.provider);
	const open = async () => Harness.open(await openNodeSqliteStorage(join(folder, "harness.sqlite")), { models, registry }, context);
	try {
		const harness = await open();
		try {
			const root = await harness.root(context, { agent: { model: { provider: "faux", modelId: "faux-1" } } });
			async function tool(name: string, args: Record<string, unknown> = {}) {
				faux.setResponses([fauxAssistantMessage(fauxToolCall(name, args), { stopReason: "toolUse" }), fauxAssistantMessage("Workbench only.")]);
				await (await root.submit({ type: "input", content: "Use workbench tool." }, context)).wait(context);
			}
			const approvals = async () => approvalView(await harness.snapshot(Approvals, context)).requests;
			const item = async () => pieceView(await harness.snapshot(Pieces, context), await approvals())[0];
			let lastHtml: string | undefined;
			const htmlUrl = "/api/pieces/nathan/preview.html", pdfUrl = "/api/pieces/nathan/preview.pdf";
			const preview = piecePreviewRoute(async () => readApprovedPiece(await harness.snapshot(Pieces, context), await approvals(), async () => {
				if (!loaded) throw new Error("source missing");
				return loaded;
			}), async (html) => {
				lastHtml = html;
				return process.env.BODE_CHROMIUM_BIN ? printLocalPdf(html, process.env.BODE_CHROMIUM_BIN) : Buffer.from("synthetic PDF adapter proof");
			});
			async function denied() {
				lastHtml = undefined;
				assert.equal((await preview("GET", htmlUrl))?.status, 404);
				assert.equal((await preview("GET", pdfUrl))?.status, 404);
				assert.equal(lastHtml, undefined, "denied requests must never run the printer");
			}
			const ref = ({ revision_id, version_sha256 }: Awaited<ReturnType<typeof item>>) => ({ revision_id, version_sha256 });
			await tool("test_piece", { revision_id: "missing", version_sha256: "missing" });
			assert.equal(await item(), undefined);
			assert.equal((await approvals()).length, 0);
			await denied();
			await tool("draft_piece");
			let current = await item();
			assert.equal(current.test_status, "pending");
			assert.equal(current.render_eligible, false);
			assert.equal((await approvals()).length, 0);
			await denied();
			await tool("test_piece", ref(current));
			current = await item();
			assert.equal(current.test_status, "passed");
			await denied();
			assert.deepEqual(current.tests.map(({ status }) => status), ["passed", "passed", "passed", "unavailable"]);
			assert.equal(current.tests[2].reference_only, true);
			const [card] = await approvals();
			assert("purpose" in card && card.purpose === "piece_review");
			assert.deepEqual(ref(card as typeof current), ref(current));
			assert.deepEqual(card.source, current.source);
			assert.deepEqual(card.sentences, current.sentences);
			assert.deepEqual(card.decisions, { ambtenaar: null, jurist: null });

			const origin = "http://127.0.0.1:8770";
			const handler = approvalDecisionHandler(origin, (write) => root.commit(write, context));
			async function decide(role: "ambtenaar" | "jurist", card: { id: string; version_sha256: string }, decision = "approve") {
				return handler(Object.assign(Readable.from([JSON.stringify({ request_id: card.id, version_sha256: card.version_sha256, decision, role })]), {
					url: "/api/approvals/decision", method: "POST", headers: { origin, "content-type": "application/json" },
				}) as unknown as IncomingMessage);
			}
			assert.equal((await decide("ambtenaar", card))?.status, 200);
			assert.equal((await item()).render_eligible, false);
			await denied();
			assert.equal((await decide("jurist", card))?.status, 200);
			assert.deepEqual(await item(), { ...current, render_eligible: true });
			const htmlReply = await preview("GET", htmlUrl);
			assert.equal(htmlReply?.status, 200);
			const previewHeading = "Voorbeeldtekst voor Nathan";
			const previewNotice = "Dit is een voorbeeld van het tekstvak, geen brief.";
			const fictionalBadge = "Fictief voorbeeld — geen echt besluit van een gemeente";
			assert(typeof htmlReply.payload === "string");
			assert(htmlReply.payload.includes(`<p>${fictionalBadge}</p><h1>${previewHeading}</h1><p>${previewNotice}</p>`));
			assert.equal((await preview("POST", htmlUrl))?.status, 405);
			const pdfReply = await preview("GET", pdfUrl);
			assert.equal(pdfReply?.status, 200);
			assert.equal(lastHtml, htmlReply.payload, "the PDF printer uses the approved HTML verbatim");
			if (process.env.BODE_CHROMIUM_BIN) {
				const rendered = execFileSync("pdftotext", ["-", "-"], { input: pdfReply.payload, encoding: "utf8" }).replace(/\s+/g, " ");
				assert(rendered.includes(`${fictionalBadge} ${previewHeading} ${previewNotice}`));
				for (const { text } of source.review_sample) assert(rendered.includes(text), `missing PDF sentence: ${text}`);
				for (const id of Object.keys(source.source.catalog)) assert(rendered.includes(id), `missing PDF source: ${id}`);
			}
			const staleDuringPrint = piecePreviewRoute(async () => readApprovedPiece(await harness.snapshot(Pieces, context),
				await approvals(), async () => loaded), async () => {
				await tool("test_piece", ref(current));
				return Buffer.from("synthetic stale PDF proof");
			});
			assert.equal((await staleDuringPrint("GET", pdfUrl))?.status, 404);
			assert.equal((await decide("jurist", card))?.status, 409);
			const retested = (await approvals()).find((r) => r.current)!;
			assert.deepEqual(retested.decisions, { ambtenaar: null, jurist: null });
			assert.equal((await decide("ambtenaar", retested))?.status, 200);
			assert.equal((await decide("jurist", retested))?.status, 200);
			loaded = { ...source, source_version: "changed" };
			await denied();
			loaded = source;
			assert.throws(() => execFileSync("python3", ["-B", file, "make", "nathan", folder], { stdio: "pipe" }));
			await tool("draft_piece", { sentences: [{ text: `${source.review_sample[0].text} `, source_ids: ["nathan-minor"] }] });
			let revised = await item();
			await denied();
			assert.notEqual(revised.version_sha256, current.version_sha256);
			assert.equal(revised.test_status, "pending");
			assert.equal((await decide("jurist", card))?.status, 409);
			await tool("test_piece", ref(current));
			assert.deepEqual(await item(), revised);
			loaded = { ...source, source_version: "changed" };
			await tool("test_piece", ref(revised));
			revised = await item();
			assert.equal(revised.test_status, "failed");
			assert.equal((await approvals()).find((r) => r.current), undefined);
			await denied();
			loaded = null;
			await tool("test_piece", ref(revised));
			assert.equal((await item()).test_status, "unavailable");
			await denied();
			loaded = source;
			await tool("draft_piece", { sentences: source.review_sample });
			await tool("test_piece", ref(await item()));
			const rejected = (await approvals()).find((r) => r.current)!;
			assert.notEqual(rejected.revision_id, card.revision_id);
			assert.equal(rejected.version_sha256, card.version_sha256);
			assert.deepEqual(rejected.decisions, { ambtenaar: null, jurist: null });
			assert.equal((await decide("jurist", rejected, "reject"))?.status, 200);
			assert.equal((await decide("ambtenaar", rejected))?.status, 200);
			await denied();
		} finally {
			await harness.close(context);
		}
		const reopened = await open();
		try {
			const savedCards = approvalView(await reopened.snapshot(Approvals, context)).requests;
			assert.deepEqual(Object.fromEntries(Object.entries(savedCards.find((card) => card.current)!.decisions)
				.map(([role, result]) => [role, result?.decision])), { ambtenaar: "approve", jurist: "reject" });
			assert.equal(pieceView(await reopened.snapshot(Pieces, context), savedCards)[0].render_eligible, false);
			const readEvents = async (key: string) => (await reopened.snapshot(CaseTrail, key, context))?.events;
			const events = await readEvents("nathan") ?? [];
			const route = trailRoute((key) => key === "nathan", readTrail, readEvents);
			const reply = await route("GET", "/api/trail?case=nathan");
			const root = await reopened.root(context);
			faux.setResponses([fauxAssistantMessage(fauxToolCall("read_trail", { case: "nathan" }, { id: "nathan-parity" }),
				{ stopReason: "toolUse" }), fauxAssistantMessage("Trail read.")]);
			await (await root.submit({ type: "input", content: "Read the Nathan trail." }, context)).wait(context);
			const page = await root.entries({}, 100, undefined, context);
			const result = page.items.flatMap((entry) => entry.model ?? []).find((msg) => msg.role === "toolResult"
				&& msg.toolCallId === "nathan-parity");
			assert(result?.role === "toolResult" && !result.isError && result.content[0].type === "text");
			assert.deepEqual(reply, { status: 200, body: JSON.parse(result.content[0].text) });
			const input = await readTrail("nathan");
			assert.deepEqual(input.fixture_decision, { kind: "before_decision", stage: "before_decision", result: null });
			assert.equal(input.rule.source, source.source.catalog["nathan-authority-rule"]);
			assert.equal(input.input.projection_sha256, source.source.projection_sha256);
			assert.equal(String(input.input.facts[2].value), "1");
			assert.deepEqual(input.input.artifacts, {});
			assert.deepEqual(reply, { status: 200, body: { ...input,
				system_actions: events.filter((event) => event.kind === "system"),
				human_decisions: events.filter((event) => event.kind === "human_decision") } });
			assert.deepEqual(await readEvents("nathan"), events);
			assert.equal(events.filter((event) => event.kind === "human_decision").length, 6);
			assert.equal(events.filter((event) => event.kind === "system" && event.action === "piece_test").length, 5);
		} finally {
			await reopened.close(context);
		}
	} finally {
		await rm(folder, { recursive: true, force: true });
	}
});
