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
import { ActiveChat, activeChatRoute, openActiveChat } from "./active_chat.ts";
import { printLocalPdf } from "./local_pdf.ts";
import { assembleRuleSlots, ruleSlotLetterRoute, ruleSlotLetterTools } from "./rule_slot_letters.ts";
import { RuleSlots, generateRuleSlot, generateSlotExtension, preUpgradeBaselineTools, resetCaseSlots, ruleSlotView, type Catalog } from "./rule_slot_store.ts";
import { caseResetRoute } from "./case_reset_route.ts";
import { bindSentence, blockId, blockVersion, verifyBlock, type BlockKey } from "./rule_slots.ts";
import { authoredSentences, authoringRequest, type DraftRequest } from "./rule_slot_authoring.ts";
import { CaseTrail } from "./trail.ts";
import { pieceGenerationRoute } from "./piece_generation_route.ts";

// Captured from the pre-M-711 runtime, independent of future catalog/digest calculations.
const PRE_UPGRADE_VERSIONS = {
	"rni_minor/initial-explanation": "613fe83698fce2183aba804905f30fcbeb303615a08758f233e312dc15919d97",
	"shared-minority/under-18": "79d03f86cd4cff152e492ecabdb56421d60a8e390986178207b3e94aef1cd007",
	"rni_minor/rule-and-facts": "5348ca852b54a6b6f2f871343e95e2236bf618e83f29fa617091c1c0e023db1e",
	"rni_minor/next-steps": "4ee68d85529c86f46855c0b365426a8452eac15c6bc789bb299b20b5a1cf1966",
	"parents_married_during_childhood/initial-explanation": "3c05215742323f00494221b77ac0f5ad37a75524814691d8616443f12e042420",
	"parents_married_during_childhood/rule-and-facts": "00faa879819d349eb6e7652a5a29049faa216672591c098db937b1838cad81d2",
	"parents_married_during_childhood/next-steps": "b8a0444bbfc64edeb9f890dd6c0ca37107f5286317eaa72864975dc2d63c6abb",
};

test("isolated simulated role actions clear eight exact blocks; Nathan reuses the tested age block", async () => {
	const pipeline = fileURLToPath(new URL("./pipeline.py", import.meta.url));
	const full: Catalog = JSON.parse(execFileSync("python3", ["-B", pipeline, "rule_slot_input"], { encoding: "utf8" }));
	// The fourth case has its own test below. The first three run here without it: their eight blocks are the same with or without it.
	const data: Catalog = { blocks: full.blocks.filter((block) => !block.targets.some((target) => target.case === "nathansamen")),
		profiles: full.profiles.filter((row) => row.case !== "nathansamen") };
	assert.equal(data.blocks.length, 8);
	assert.equal(data.blocks.flatMap((block) => block.draft ?? []).length, 31);
	const courtContract = data.blocks.find((block) => block.authoring)!;
	assert.equal(courtContract.draft, undefined);
	const policy = courtContract.authoring!;
	const accepted = ["Volgens het persoonsregister heeft maar één ouder gezag.",
		"Die registratie komt uit een uittreksel van het gezagsregister van de rechtbank.",
		"Het programma meldt dat alleen {sole_holder} gezag heeft over {subject}."];
	const authoringPacket = authoringRequest(policy);
	const packetText = JSON.stringify(authoringPacket);
	assert(!/Nathan|Klaartje|fixture|nathan-|http/.test(packetText));
	for (const fixture of accepted) assert(!packetText.includes(fixture));
	const valid = authoredSentences(JSON.stringify(accepted), policy)!;
	assert(verifyBlock(blockVersion(courtContract, valid), courtContract).every((test) => test.status === "passed"));
	const oldCourt = blockVersion({ ...courtContract, authoring: { ...policy, id: "court-extract-claims-v1" } }, valid);
	assert.equal(verifyBlock(oldCourt, courtContract)[0].status, "failed", "retired Nathan policy must fail provenance");
	const negatives: [number, string][] = [
		[0, "Nathan staat in het persoonsregister."], [0, "Volgens het persoonsregister heeft 1 ouder gezag."],
		[1, "Die registratie komt uit een uittreksel van maart."], [1, "Die registratie komt van Koning Ko."],
		[2, "Volgens het programma heeft alleen {subject} gezag over {sole_holder}."],
		[2, "Volgens het programma heeft alleen {sole_holder} gezag over Nathan."],
		[2, "Volgens het programma heeft alleen {sole_holder} gezag."],
		[2, "Volgens het programma heeft alleen {sole_holder} {sole_holder} gezag over {subject}."],
	];
	for (const [position, bad] of negatives) {
		const sentences = authoredSentences(JSON.stringify(accepted.with(position, bad)), policy)!;
		assert.equal(verifyBlock(blockVersion(courtContract, sentences), courtContract).at(-1)?.status, "failed");
	}
	assert.equal(authoredSentences(JSON.stringify([...accepted, "extra"]), policy), null);
	const wrongRefs = authoredSentences(JSON.stringify(accepted), policy)!;
	wrongRefs[1].source_ids.reverse();
	assert.equal(verifyBlock(blockVersion(courtContract, wrongRefs), courtContract)[1].status, "failed");
	assert.throws(() => bindSentence("{subject}", { subject: "{sole_holder}" }));
	assert.throws(() => bindSentence("{{subject}}", { subject: "Mees" }));
	assert.throws(() => bindSentence("{missing}", {}));
	const directory = await mkdtemp(join(tmpdir(), "bode-rule-slot-"));
	const models = createModels();
	const faux = fauxProvider(); models.setProvider(faux.provider);
	const registry = createRegistry();
	const legacyRegistry = createRegistry();
	let available = true;
	const readCatalog = async () => { if (!available) throw new Error("unavailable"); return data; };
	const open = async (selected = registry) => Harness.open(await openNodeSqliteStorage(join(directory, "rule-slots.sqlite")), { models, registry: selected }, context);
	let harness: Awaited<ReturnType<typeof open>>;
	const cards = async () => approvalView(await harness.snapshot(Approvals, context)).requests;
	const store = () => harness.snapshot(RuleSlots, context);
	const approvedEvidence = async () => (await cards()).filter((row) => row.current && "purpose" in row
		&& row.purpose === "rule_slot_review" && Object.hasOwn(PRE_UPGRADE_VERSIONS, row.block_id) && row.decisions.ambtenaar?.decision === "approve"
		&& row.decisions.jurist?.decision === "approve");
	let beforeRestart: Awaited<ReturnType<typeof approvedEvidence>> = [];
	let durableStateBeforeRestart: unknown;
	const durableState = async () => ({ cards: await harness.snapshot(Approvals, context), slots: await store(),
		trails: await Promise.all(data.profiles.map(({ case: key }) => harness.snapshot(CaseTrail, key, context))) });
	const agent = { model: { provider: "faux", modelId: "faux-1" } };
	let newChatId: string | null = null;
	const read = async (key: string) => { const latest = await cards(); return assembleRuleSlots(await readCatalog(), await store(), latest, key); };
	let response = JSON.stringify(accepted);
	const authorCalls: DraftRequest[] = [];
	const generate = generateRuleSlot(readCatalog, async (request) => { authorCalls.push(request); return response; });
	legacyRegistry.install(preUpgradeBaselineTools(readCatalog));
	legacyRegistry.install(ruleSlotLetterTools(readCatalog, read, true));
	registry.install(generateSlotExtension(generate));
	registry.install(ruleSlotLetterTools(readCatalog, read, true));
	try {
		harness = await open(legacyRegistry);
		try {
			let root = await harness.root(context, { agent });
			let call = 0;
			async function tool(name: string, args: Record<string, unknown> = {}) {
				const id = `test-call-${++call}`;
				faux.setResponses([fauxAssistantMessage(fauxToolCall(name, args, { id }), { stopReason: "toolUse" }), fauxAssistantMessage("Workbench result.")]);
				await (await root.submit({ type: "input", content: name }, context)).wait(context);
				const page = await root.entries({}, 20, undefined, context);
				const result = page.items.flatMap((row) => row.model ?? []).find((row) => row.role === "toolResult" && row.toolCallId === id);
				assert(result?.role === "toolResult" && !result.isError && result.content[0].type === "text");
				return JSON.parse(result.content[0].text);
			}
			const origin = "http://127.0.0.1:8770";
			const decideRoute = approvalDecisionHandler(origin, (work) => root.commit(work, context));
			async function decide(role: "ambtenaar" | "jurist", request_id: string, version_sha256: string, decision = "approve") {
				return decideRoute(Object.assign(Readable.from([JSON.stringify({ request_id, version_sha256, decision, role })]),
					{ url: "/api/approvals/decision", method: "POST", headers: { origin, "content-type": "application/json" } }) as unknown as IncomingMessage);
			}
			let printInput: string | undefined;
			const routes = ruleSlotLetterRoute(read, async (html) => {
				printInput = html;
				return process.env.BODE_CHROMIUM_BIN ? printLocalPdf(html, process.env.BODE_CHROMIUM_BIN) : Buffer.from("offline fixture");
			}, true);
			const url = (key: string, type: string) => `/api/letters/${key}/preview.${type}`;
			async function denied(key: string) {
				printInput = undefined;
				for (const type of ["html", "pdf"]) assert.equal((await routes("GET", url(key, type)))?.status, 404);
				assert.equal(printInput, undefined);
			}
			assert.deepEqual(await cards(), []);
			assert.deepEqual((await tool("list_cases")).map((row: { case: string }) => row.case), ["mees", "bert", "nathan"]);
			for (const key of ["mees", "bert", "nathan"]) {
				const blocked = await tool("make_letter", { case: key });
				assert.equal(blocked.status, "blocked");
				assert.equal(blocked.blockers.length, key === "nathan" ? 2 : 4);
				assert(blocked.blockers.every((row: { status: string }) => row.status === "missing"));
				assert.equal((await tool("inspect_letter", { case: key })).document, null);
				await denied(key);
			}
			const gate = async (key: BlockKey) => {
				const draft = await tool("draft_piece", key);
				assert.equal(draft.status, "pending", JSON.stringify(draft));
				const { revision_id, version_sha256 } = draft;
				const tested = await tool("test_piece", { ...key, revision_id, version_sha256 });
				assert.equal(tested.test_status, "passed");
				assert.equal(tested.tests.length, 3);
				assert.equal(tested.meaning_advisory, "unavailable");
				const request = tested.review_request_id;
				assert.equal((await decide("ambtenaar", request, "f".repeat(64)))?.status, 409);
				assert.equal((await decide("ambtenaar", request, version_sha256))?.status, 200);
				for (const target of tested.targets) assert.equal((await read(target.case))?.manifest.slots.find((s) => s.block_key === blockId(key))?.status, "awaiting_approval");
				assert.equal((await decide("jurist", request, version_sha256))?.status, 200);
				return { revision_id, version_sha256, request };
			};
			const shared = data.blocks.find((block) => block.rule_id === "shared-minority")!;
			const first = await gate({ rule_id: shared.rule_id, slot_id: shared.slot_id });
			for (const key of ["mees", "bert", "nathan"]) {
				const age = (await read(key))?.manifest.slots.find((slot) => slot.slot_id === "under-18");
				assert.equal(age?.version_sha256, first.version_sha256);
				assert.equal(age?.status, "ready");
				assert(age?.source_refs.minor.url?.endsWith(`#L${{ mees: 21, bert: 20, nathan: 43 }[key]}`));
			}
			const nathan = data.profiles.find((profile) => profile.case === "nathan")!.keys[1];
			for (const block of data.blocks.filter((block) => ![blockId(shared), blockId(nathan)].includes(blockId(block)))) {
				await gate({ rule_id: block.rule_id, slot_id: block.slot_id });
			}
			for (const key of ["mees", "bert"]) assert.equal((await tool("make_letter", { case: key })).status, "ready");
			assert.deepEqual((await tool("make_letter", { case: "nathan" })).blockers.map((b: { slot_id: string }) => b.slot_id), ["court-record-and-sole-holder"]);
			await denied("nathan");
			beforeRestart = await approvedEvidence();
			assert.equal(beforeRestart.length, 7);
			assert.deepEqual(Object.fromEntries(beforeRestart.map((row) => [(row as { block_id: string }).block_id, row.version_sha256])), PRE_UPGRADE_VERSIONS);
			const beforeUpgrade = await durableState();
			await harness.close(context);
			harness = await open();
			root = await harness.root(context, { agent });
			assert.deepEqual(await durableState(), beforeUpgrade);
			for (const slug of ["mees", "bert"]) assert.equal((await read(slug))?.manifest.status, "ready");
			const courtId = blockId(nathan);
			const viewSlot = async (key: string) => ruleSlotView(data, await store(), await cards()).find((slot) => slot.block_id === key)!;
			assert.deepEqual((await viewSlot(blockId(shared))).applies_to, ["mees", "bert", "nathan"]);
			assert.equal((await viewSlot(courtId)).action?.kind, "generate");
			let token = 0;
			const generateRoute = pieceGenerationRoute("127.0.0.1:8770", generate, () => ({
				read: async () => ({ store: await store(), cards: await cards() }), commit: (change) => root.commit(change, context),
				id: `route-${++token}`, now: () => 1,
			}));
			const button = (input: unknown, overrides: object = {}) => generateRoute(Object.assign(Readable.from([JSON.stringify(input)]),
				{ url: "/api/pieces/generate", method: "POST", headers: { host: "127.0.0.1:8770", origin,
					"content-type": "application/json", ...overrides } }) as unknown as IncomingMessage);
			const fresh = { block_id: courtId, expected_revision_id: null };
			assert.equal((await button(fresh, { origin: "null" }))?.status, 403);
			assert.equal((await button({ ...fresh, feedback: { wording: "Invent a fact about Nathan" } }))?.status, 400);
			assert.equal(authorCalls.length, 0);
			response = "unparseable draft";
			assert.equal((await button(fresh))?.status, 503);
			assert.equal((await viewSlot(courtId)).status, "missing");
			const needsReview = accepted.with(1, "De gemeente heeft het gezagsregister geraadpleegd.");
			response = JSON.stringify(needsReview);
			assert.equal((await button(fresh))?.status, 200);
			const initial = await viewSlot(courtId);
			assert.equal(initial.status, "awaiting_approval"); // Structural pass is not a meaning pass.
			assert.equal(initial.tests.length, 3);
			assert(initial.review_request_id && initial.version_sha256 && initial.revision_id);
			assert.equal((await decide("ambtenaar", initial.review_request_id, initial.version_sha256))?.status, 200);
			await denied("nathan");
			assert.equal((await decide("jurist", initial.review_request_id, initial.version_sha256, "reject"))?.status, 200);
			assert.equal((await viewSlot(courtId)).action?.kind, "revise");
			assert.equal((await button(fresh))?.status, 409);
			const revise = { block_id: courtId, expected_revision_id: initial.revision_id };
			assert.equal((await button(revise))?.status, 400);
			assert.equal((await button({ ...revise, feedback: { wording: "clearer_source" } }))?.status, 422);
			assert.equal((await viewSlot(courtId)).revision_id, initial.revision_id);
			response = JSON.stringify(accepted.with(2, negatives[4][1]));
			const bad = await tool("generate_piece", { ...revise, feedback: { wording: "clearer_source" } });
			assert.equal(bad.status, "failed");
			assert.equal(bad.review_request_id, null);
			await denied("nathan");
			response = JSON.stringify(accepted);
			let updated = await tool("generate_piece", { block_id: courtId, expected_revision_id: bad.revision_id });
			assert.equal(updated.status, "awaiting_approval");
			assert.notEqual(updated.version_sha256, initial.version_sha256);
			assert.deepEqual(updated.sentences.map((row: { text: string }) => row.text), accepted);
			assert.deepEqual(authorCalls.slice(0, 2), [authoringPacket, authoringPacket]);
			for (const pkt of authorCalls.slice(2)) assert.deepEqual(pkt, authoringRequest(policy, "clearer_source"));
			const review = (await cards()).find((card) => card.id === updated.review_request_id)!;
			assert.deepEqual(review.decisions, { ambtenaar: null, jurist: null });
			assert.equal((await decide("jurist", initial.review_request_id, initial.version_sha256))?.status, 409);
			// A live block can be drafted again while it awaits approval: the same text is refused, a new text replaces the card.
			assert.equal((await viewSlot(courtId)).action?.kind, "regenerate");
			assert.equal((await button({ block_id: courtId, expected_revision_id: updated.revision_id }))?.status, 422);
			response = JSON.stringify(accepted.with(1, "De gemeente heeft het register van de rechtbank bekeken."));
			const redraft = await tool("generate_piece", { block_id: courtId, expected_revision_id: updated.revision_id, feedback: { wording: "shorter" } });
			assert.equal(redraft.status, "awaiting_approval");
			assert.notEqual(redraft.version_sha256, updated.version_sha256);
			assert.equal((await decide("jurist", updated.review_request_id, updated.version_sha256))?.status, 409);
			response = JSON.stringify(accepted);
			updated = await tool("generate_piece", { block_id: courtId, expected_revision_id: redraft.revision_id });
			assert.equal(updated.status, "awaiting_approval");
			assert.equal((await decide("jurist", updated.review_request_id, updated.version_sha256))?.status, 200);
			await denied("nathan");
			assert.equal((await decide("ambtenaar", updated.review_request_id, updated.version_sha256))?.status, 200);
			assert.equal((await tool("make_letter", { case: "nathan" })).status, "ready");
			// Approved live text offers a redraft; a redraft with the same text changes nothing.
			assert.equal((await viewSlot(courtId)).action?.kind, "regenerate");
			assert.equal((await button({ block_id: courtId, expected_revision_id: updated.revision_id }))?.status, 422);
			assert.equal((await viewSlot(courtId)).status, "ready");
			assert.deepEqual(await approvedEvidence(), beforeRestart);
			for (const key of ["mees", "bert", "nathan"]) {
				const result = await tool("inspect_letter", { case: key });
				const rows = result.document.blocks.flatMap((block: { sentences: unknown[] }) => block.sentences);
				const targets = data.profiles.find((row) => row.case === key)!.keys.flatMap((block) => {
					const contract = data.blocks.find((entry) => blockId(entry) === blockId(block))!;
					const target = contract.targets.find((target) => target.case === key)!;
					return contract.authoring ? authoredSentences(JSON.stringify(accepted), policy)!.map((row) =>
						({ ...row, text: bindSentence(row.text, target.bindings) })) : target.sentences;
				});
				assert.deepEqual(rows, targets);
				const html = await routes("GET", url(key, "html"));
				const pdf = await routes("GET", url(key, "pdf"));
				assert.equal(html?.status, 200);
				assert.equal(pdf?.status, 200);
				assert.equal(printInput, html?.payload);
				const digital = JSON.parse(String((await routes("GET", `/api/letters/${key}/digital`))?.payload));
				assert.equal(digital.assembly_sha256, result.document.assembly_sha256);
				assert.equal(digital.html, html?.payload);
				assert.deepEqual(digital.sentences, Object.fromEntries(targets.map(({ id, text }) => [id, text])));
				const linked = ruleSlotLetterRoute(read, async () => Buffer.from(""), true, (slug) => ({ url: `http://10.0.0.1:8765/brief/${slug}`, qr: "data:image/png;base64,AA==" }));
				const aside = `<aside class="digital"><img src="data:image/png;base64,AA=="`;
				for (const path of [url(key, "html"), `/brief/${key}`]) {
					const page = String((await linked("GET", path))?.payload);
					assert(page.includes(aside) && page.includes(`<small>http://10.0.0.1:8765/brief/${key}</small>`));
				}
				assert(!JSON.parse(String((await linked("GET", `/api/letters/${key}/digital`))?.payload)).html.includes("<aside"));
				const nathanHeading = "Uitleg over het gezag van Nathan";
				const nathanNotice = "Deze voorbeeldbrief legt uit wat het programma in deze fictieve situatie over gezag heeft gevonden. Dit is geen besluit van de gemeente.";
				const outHtml = String(html?.payload);
				assert.equal(outHtml.includes(`<h1>${nathanHeading}</h1><p>${nathanNotice}</p>`), key === "nathan");
				assert(!outHtml.includes("geen brief"));
				assert.equal(result.manifest.notice, key === "nathan" ? nathanNotice : undefined);
				if (key === "nathan") assert.equal(result.manifest.heading, nathanHeading);
				if (process.env.BODE_CHROMIUM_BIN) {
					assert(Buffer.isBuffer(pdf?.payload));
					const printed = execFileSync("pdftotext", ["-", "-"], { input: pdf.payload, encoding: "utf8" }).replace(/\s+/g, " ");
					for (const { text } of targets) assert(printed.includes(text), `missing printed sentence for ${key}`);
					assert.equal(printed.includes(`${nathanHeading} ${nathanNotice}`), key === "nathan");
					assert(!printed.includes("geen brief"));
				}
			}
			let documentAvailable = true;
			const racingPdf = ruleSlotLetterRoute((slug) => documentAvailable ? read(slug) : Promise.resolve(null), async () => {
				documentAvailable = false;
				return Buffer.from("must not escape once eligibility changes");
			}, true);
			assert.equal((await racingPdf("GET", url("nathan", "pdf")))?.status, 404);
			durableStateBeforeRestart = await durableState();
		} finally { await harness.close(context); }
		harness = await open();
		try {
			assert.equal((await read("mees"))?.manifest.status, "ready");
			assert.equal((await read("bert"))?.manifest.status, "ready");
			assert.equal((await read("nathan"))?.manifest.status, "ready");
			assert.deepEqual(await approvedEvidence(), beforeRestart);
			assert.deepEqual(await durableState(), durableStateBeforeRestart);
			const root = await harness.root(context, { agent });
			const chat = await openActiveChat(harness, root, agent, context);
			assert.equal(chat.state().conversation_id, String(root.id));
			const authority = "127.0.0.1:8770";
			const chatRoute = activeChatRoute(chat, authority);
			const newPath = "/api/conversations/new";
			const request = (url: string, data: string, extra: Record<string, string> = {}, method = "POST") =>
				chatRoute(Object.assign(Readable.from([data]), { url, method, headers: { host: authority,
					origin: `http://${authority}`, "content-type": "application/json", ...extra } }) as unknown as IncomingMessage);
			const expected = JSON.stringify({ conversation_id: String(root.id) });
			assert.equal((await request(newPath, expected, {}, "GET"))?.status, 405);
			assert.equal((await request(newPath, expected, { origin: "null" }))?.status, 403);
			assert.equal((await request("/api/message", '{"content":"test"}', { origin: "null" }))?.status, 403);
			assert.equal((await request("/api/message", '{"content":"test"}', { host: "wrong" }))?.status, 403);
			assert.equal((await request("/api/message", '{"content":"test"}', { "content-type": "text/plain" }))?.status, 400);
			assert.equal((await request(newPath, "é".repeat(257)))?.status, 413);
			assert.equal((await request("/api/message", "x".repeat(16_385)))?.status, 413);
			assert.equal((await request(newPath, "{"))?.status, 400);
			assert.equal((await request(newPath, '{"conversation_id":"wrong"}'))?.status, 409);
			const entered = Promise.withResolvers<void>();
			const release = Promise.withResolvers<void>();
			faux.setResponses([async () => { entered.resolve(); await release.promise; return fauxAssistantMessage("Busy probe finished."); }]);
			const busy = await root.submit({ type: "input", content: "Busy probe" }, context);
			try {
				await entered.promise;
				assert.equal((await request(newPath, expected))?.status, 409);
			} finally { release.resolve(); await busy.wait(context); }
			const switched = await request(newPath, expected);
			assert.equal(switched?.status, 201);
			const id = chat.state().conversation_id;
			assert(id !== String(root.id));
			assert.deepEqual(switched?.payload, { conversation_id: id });
			newChatId = id;
			assert.equal(chat.state().conversation_id, id);
			assert.equal(chat.state().view.entries.length, 0);
			assert.equal((await request("/api/message", JSON.stringify({ conversation_id: String(root.id), content: "Must not enter the new chat" })))?.status, 409);
			assert.equal((await request(newPath, expected))?.status, 409);
			const pointer = await harness.snapshot(ActiveChat, context);
			assert(pointer?.id);
			const fresh = await harness.conversation(pointer.id, context);
			assert(fresh);
			for (const slug of ["mees", "bert"]) {
				const id = `fresh-make-${slug}`;
				faux.setResponses([fauxAssistantMessage(fauxToolCall("make_letter", { case: slug }, { id }), { stopReason: "toolUse" }),
					fauxAssistantMessage("Workbench result.")]);
				assert.equal((await request("/api/message", JSON.stringify({ conversation_id: chat.state().conversation_id,
					content: "Assemble from the eligible cache" })))?.status, 202);
				await fresh.waitForIdle(context);
				const result = (await fresh.entries({}, 10, undefined, context)).items.flatMap((row) => row.model ?? [])
					.find((row) => row.role === "toolResult" && row.toolCallId === id);
				assert(result?.role === "toolResult" && !result.isError && result.content[0].type === "text");
				assert.equal(result.content[0].text, JSON.stringify((await read(slug))?.manifest));
			}
			assert.deepEqual(await approvedEvidence(), beforeRestart);
			const events = (await harness.snapshot(CaseTrail, "nathan", context))?.events ?? [];
			assert(events.some((event) => event.kind === "human_decision" && event.block_id === "shared-minority/under-18"));
		} finally { await harness.close(context); }
		harness = await open();
		try {
			const chat = await openActiveChat(harness, await harness.root(context, { agent }), agent, context);
			assert.equal(chat.state().conversation_id, newChatId);
			assert.deepEqual(await approvedEvidence(), beforeRestart);
		} finally { await harness.close(context); }
	} finally { await rm(directory, { recursive: true, force: true }); }
});

test("a rejected pinned baseline without a source-pinned alternative cannot be regenerated", async () => {
	const pipeline = fileURLToPath(new URL("./pipeline.py", import.meta.url));
	const catalog: Catalog = JSON.parse(execFileSync("python3", ["-B", pipeline, "rule_slot_input"], { encoding: "utf8" }));
	const directory = await mkdtemp(join(tmpdir(), "bode-rejected-baseline-"));
	try {
		const models = createModels();
		const harness = await Harness.open(await openNodeSqliteStorage(join(directory, "slots.sqlite")), { models, registry: createRegistry() }, context);
		try {
			const root = await harness.root(context);
			let authorCalls = 0;
			const generate = generateRuleSlot(async () => catalog, async () => { authorCalls++; throw new Error("should not call authoring"); });
			const read = async () => ({ store: await harness.snapshot(RuleSlots, context), cards: approvalView(await harness.snapshot(Approvals, context)).requests });
			let task = 0;
			const access = () => ({ read, commit: (fn) => root.commit(fn, context), id: `host-${++task}`, now: () => task });
			const block_id = "shared-minority/under-18";
			const drafted = await generate({ block_id, expected_revision_id: null }, access());
			assert.equal(drafted.status, 200);
			assert("review_request_id" in drafted.payload);
			const { review_request_id, revision_id, version_sha256 } = drafted.payload;
			assert(review_request_id && revision_id && version_sha256);
			assert.equal(version_sha256, PRE_UPGRADE_VERSIONS[block_id]);
			const origin = "http://127.0.0.1:8770";
			const decide = approvalDecisionHandler(origin, (work) => root.commit(work, context));
			assert.equal((await decide(Object.assign(Readable.from([JSON.stringify({ request_id: review_request_id, version_sha256,
				role: "ambtenaar", decision: "reject" })]), { url: "/api/approvals/decision", method: "POST",
				headers: { origin, "content-type": "application/json" } }) as unknown as IncomingMessage))?.status, 200);
			const rejected = await read();
			const row = ruleSlotView(catalog, rejected.store, rejected.cards).find((item) => item.block_id === block_id)!;
			assert.equal(row.status, "rejected");
			assert.equal(row.action, null);
			for (const key of ["mees", "bert", "nathan"]) assert.equal(assembleRuleSlots(catalog, rejected.store, rejected.cards, key)?.manifest.slots
				.find((slot) => slot.block_key === block_id)?.status, "rejected");
			assert.deepEqual(await generate({ block_id, expected_revision_id: revision_id, feedback: { wording: "shorter" } }, access()),
				{ status: 409, payload: { error: "action_not_allowed" } });
			assert.deepEqual(await read(), rejected);
			assert.equal(authorCalls, 0);
		} finally { await harness.close(context); }
	} finally { await rm(directory, { recursive: true, force: true }); }
});

test("a reviewer reports one source as an algorithm error: the block leaves every letter, offers no redraft, and the trail names the source", async () => {
	const pipeline = fileURLToPath(new URL("./pipeline.py", import.meta.url));
	const catalog: Catalog = JSON.parse(execFileSync("python3", ["-B", pipeline, "rule_slot_input"], { encoding: "utf8" }));
	const directory = await mkdtemp(join(tmpdir(), "bode-algorithm-error-"));
	try {
		const harness = await Harness.open(await openNodeSqliteStorage(join(directory, "slots.sqlite")), { models: createModels(), registry: createRegistry() }, context);
		try {
			const root = await harness.root(context);
			const generate = generateRuleSlot(async () => catalog, async () => { throw new Error("should not call authoring"); });
			const read = async () => ({ store: await harness.snapshot(RuleSlots, context), cards: approvalView(await harness.snapshot(Approvals, context)).requests });
			let task = 0;
			const access = () => ({ read, commit: (fn) => root.commit(fn, context), id: `host-${++task}`, now: () => task });
			const block_id = "shared-minority/under-18";
			const drafted = await generate({ block_id, expected_revision_id: null }, access());
			assert("review_request_id" in drafted.payload);
			const { review_request_id, revision_id, version_sha256 } = drafted.payload;
			const contract = catalog.blocks.find((block) => blockId(block) === block_id)!;
			const [source_id, other] = Object.keys(contract.targets[0].sources);
			const origin = "http://127.0.0.1:8770";
			const route = approvalDecisionHandler(origin, (work) => root.commit(work, context), () => 7);
			const decide = async (body: object) => (await route(Object.assign(Readable.from([JSON.stringify({ request_id: review_request_id, version_sha256, ...body })]),
				{ url: "/api/approvals/decision", method: "POST", headers: { origin, "content-type": "application/json" } }) as unknown as IncomingMessage))?.status;
			const report = { role: "jurist", decision: "algorithm_error" };
			assert.equal(await decide(report), 400); // A report must name a source.
			assert.equal(await decide({ ...report, source_id: "not-a-source" }), 400);
			assert.equal(await decide({ role: "jurist", decision: "approve", source_id }), 400);
			assert.equal((await read()).cards[0].decisions.jurist, null);
			assert.equal(await decide({ ...report, source_id }), 200);
			assert.equal(await decide({ ...report, source_id }), 200); // The same report again changes nothing.
			if (other) assert.equal(await decide({ ...report, source_id: other }), 409);
			assert.equal(await decide({ role: "jurist", decision: "approve" }), 409);
			// The other role's approval cannot outvote the report.
			assert.equal(await decide({ role: "ambtenaar", decision: "approve" }), 200);
			const reported = await read();
			assert.deepEqual(reported.cards[0].decisions.jurist, { decision: "algorithm_error", recorded_at_ms: 7, source_id });
			const row = ruleSlotView(catalog, reported.store, reported.cards).find((item) => item.block_id === block_id)!;
			assert.equal(row.status, "algorithm_error");
			assert.equal(row.action, null);
			for (const key of ["mees", "bert", "nathan"]) {
				const manifest = assembleRuleSlots(catalog, reported.store, reported.cards, key)!.manifest;
				assert.equal(manifest.status, "blocked");
				assert.equal(manifest.slots.find((slot) => slot.block_key === block_id)?.status, "algorithm_error");
				const events = (await harness.snapshot(CaseTrail, key, context))?.events.filter((event) => event.kind === "human_decision") ?? [];
				assert.deepEqual(events.map((event) => [event.role, event.decision, event.source_id]), [["jurist", "algorithm_error", source_id], ["ambtenaar", "approve", undefined]]);
			}
			assert.deepEqual(await generate({ block_id, expected_revision_id: revision_id }, access()), { status: 409, payload: { error: "action_not_allowed" } });
		} finally { await harness.close(context); }
	} finally { await rm(directory, { recursive: true, force: true }); }
});

test("the fourth case starts with both blocks missing; one request per block drafts and tests it, it shares no block, and a reset empties it again", async () => {
	const pipeline = fileURLToPath(new URL("./pipeline.py", import.meta.url));
	const catalog: Catalog = JSON.parse(execFileSync("python3", ["-B", pipeline, "rule_slot_input"], { encoding: "utf8" }));
	const slug = "nathansamen";
	const [ageId, courtId] = catalog.profiles.find((row) => row.case === slug)!.keys.map(blockId);
	const own = catalog.blocks.filter((block) => block.targets.some((target) => target.case === slug));
	assert.deepEqual(own.map(blockId), [ageId, courtId]);
	assert(own.every((block) => block.targets.length === 1));
	const drafted = ["In het persoonsregister staat dat beide ouders gezag hebben.",
		"Dat gegeven komt uit een uittreksel van het gezagsregister van de rechtbank.",
		"Volgens het programma hebben {legal_parents} samen gezag over {subject}."];
	const directory = await mkdtemp(join(tmpdir(), "bode-fourth-case-"));
	try {
		const harness = await Harness.open(await openNodeSqliteStorage(join(directory, "slots.sqlite")), { models: createModels(), registry: createRegistry() }, context);
		try {
			const root = await harness.root(context);
			const requests: DraftRequest[] = [];
			const generate = generateRuleSlot(async () => catalog, async (request) => { requests.push(request); return JSON.stringify(drafted); });
			const read = async () => ({ store: await harness.snapshot(RuleSlots, context), cards: approvalView(await harness.snapshot(Approvals, context)).requests });
			let task = 0;
			const access = () => ({ read, commit: (fn) => root.commit(fn, context), id: `host-${++task}`, now: () => task });
			const letter = async () => { const { store, cards } = await read(); return assembleRuleSlots(catalog, store, cards, slug)!; };
			const { store, cards } = await read();
			assert.deepEqual(ruleSlotView(catalog, store, cards).filter((row) => row.applies_to.includes(slug)).map((row) => [row.block_id, row.status, row.action?.kind]),
				[[ageId, "missing", "generate"], [courtId, "missing", "generate"]]);
			assert.deepEqual((await letter()).manifest.blockers.map((row) => row.status), ["missing", "missing"]);
			const origin = "http://127.0.0.1:8770";
			const decide = approvalDecisionHandler(origin, (work) => root.commit(work, context));
			for (const block_id of [ageId, courtId]) {
				const made = await generate({ block_id, expected_revision_id: null }, access());
				assert.equal(made.status, 200);
				assert("review_request_id" in made.payload && made.payload.status === "awaiting_approval");
				assert.equal((await letter()).document, null);
				const { review_request_id: request_id, version_sha256 } = made.payload;
				for (const role of ["ambtenaar", "jurist"]) assert.equal((await decide(Object.assign(Readable.from([JSON.stringify({ request_id, version_sha256, role, decision: "approve" })]),
					{ url: "/api/approvals/decision", method: "POST", headers: { origin, "content-type": "application/json" } }) as unknown as IncomingMessage))?.status, 200);
			}
			// Only the live block asks the model, and its request names no person, source or address.
			assert.equal(requests.length, 1);
			assert(!/Nathan|Klaartje|Arjan|fixture|samen-|http/.test(JSON.stringify(requests)));
			const ready = await letter();
			assert.equal(ready.manifest.status, "ready");
			assert.deepEqual(ready.document!.blocks.flatMap((block) => block.sentences.map(({ text }) => text)),
				["Nathan is jonger dan 18 jaar.", drafted[0], drafted[1], "Volgens het programma hebben Klaartje en Arjan samen gezag over Nathan."]);
			// The settings reset: both blocks are missing again, no card is current, each trail says so, and drafting starts over.
			const authority = "127.0.0.1:8770";
			const reset = caseResetRoute(authority, resetCaseSlots(async () => catalog), access);
			const post = (body: unknown, headers: Record<string, string> = {}) => reset(Object.assign(Readable.from([JSON.stringify(body)]),
				{ url: "/api/cases/reset", method: "POST", headers: { host: authority, origin, "content-type": "application/json", ...headers } }) as unknown as IncomingMessage);
			assert.equal((await post({ case: slug }, { origin: "null" }))?.status, 403);
			assert.equal((await post({ case: "unknown" }))?.status, 400);
			assert.equal((await post({ case: slug, extra: 1 }))?.status, 400);
			assert.equal((await letter()).manifest.status, "ready");
			assert.deepEqual((await post({ case: slug }))?.payload, { case: slug, reset: [ageId, courtId] });
			assert.deepEqual((await letter()).manifest.blockers.map((row) => row.status), ["missing", "missing"]);
			assert((await read()).cards.every((card) => !card.current));
			assert.equal((await harness.snapshot(CaseTrail, slug, context))?.events.filter((event) => event.kind === "system" && event.action === "piece_reset").length, 2);
			assert.deepEqual((await post({ case: slug }))?.payload, { case: slug, reset: [] });
			assert.equal((await generate({ block_id: ageId, expected_revision_id: null }, access())).status, 200);
		} finally { await harness.close(context); }
	} finally { await rm(directory, { recursive: true, force: true }); }
});

test("a live draft can be asked for a reading level; the reading score is an indication outside the tests", async () => {
	const { parseGeneration } = await import("./rule_slot_store.ts");
	const { readability } = await import("./rule_slot_authoring.ts");
	const policy = { id: "p", public_clauses: ["Regel."], rows: [{ id: "a", claim: "Bewering.", placeholders: [], source_ids: ["s"] }] };
	assert.deepEqual(authoringRequest(policy, undefined, undefined), authoringRequest(policy));
	const asked = authoringRequest(policy, undefined, "A2");
	assert.match(asked.systemPrompt, /op taalniveau A2 /);
	for (const level of ["A2:", "B1:", "B2:"]) assert(asked.systemPrompt.includes(level));
	assert.equal(JSON.parse(asked.content).taalniveau, "A2");
	assert.equal(parseGeneration({ block_id: "a/b", expected_revision_id: null, level: "B1" })?.level, "B1");
	assert.equal(parseGeneration({ block_id: "a/b", expected_revision_id: null, level: "C9" }), null);
	assert.equal(readability([]), null);
	const easy = readability([{ text: "Dit staat in de lijst." }])!, hard = readability([{ text: "De vergunningverlening geschiedt overeenkomstig de toepasselijke registratievoorschriften." }])!;
	assert(easy.score > hard.score);
});
