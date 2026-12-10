// SPDX-License-Identifier: Apache-2.0
import { defineDoc, defineExtension, defineTool, type Tx } from "@earendil-works/pi-durable";
import { arr, obj, opt, str } from "@earendil-works/pi-schema";
import { Approvals, approvalView, syncBlockReview } from "./approvals.ts";
import { appendTrailEvent } from "./trail.ts";
import { authoredSentences, authoringRequest, isLevel, isWording, readability, type AuthorDraft, type Level, type Wording } from "./rule_slot_authoring.ts";
import { blockId, blockVersion, ruleSlotDigest, verifyBlock, type BlockKey, type BlockTest, type BlockVersion, type Contract } from "./rule_slots.ts";

export type Profile = { case: string; heading: string; notice?: string; keys: BlockKey[] };
export type Catalog = { blocks: Contract[]; profiles: Profile[] };
export type ReadCatalog = () => Promise<Catalog>;
export type SlotStatus = "missing" | "pending" | "failed" | "unavailable" | "awaiting_approval" | "rejected" | "algorithm_error" | "ready";
type Run = { id: string; status: "passed" | "failed" | "unavailable"; tests: BlockTest[]; review_request_id: string | null };
type Revision = { id: string; version: BlockVersion; runs: Run[]; wording?: Wording; level?: Level };
type Slot = { active: string; revisions: Revision[] };
export type Store = Readonly<{ blocks: Record<string, Slot> }>;
export type Cards = ReturnType<typeof approvalView>["requests"];
const copy = <T,>(value: T): T => JSON.parse(JSON.stringify(value));
const same = (a: unknown, b: unknown) => ruleSlotDigest(a) === ruleSlotDigest(b);
const selected = (slot?: Slot) => slot?.revisions.find((revision) => revision.id === slot.active);

export const RuleSlots = defineDoc<{ blocks: Record<string, Slot> }>({
	kind: "bode.rule_slots", version: 1, scope: "session", initial: () => ({ blocks: {} }),
	checkpointWhen: (_value, _ops, info) => info.deltasSinceBase >= 100,
});

export function resolveSlot(contract: Contract, store?: Store, cards: Cards = []) {
	const id = blockId(contract);
	const revision = selected(store?.blocks[id]);
	const run = revision?.runs.at(-1);
	let status: SlotStatus = revision ? "pending" : "missing";
	if (revision && run) {
		if (run.status !== "passed") return { id, status: run.status, revision, run };
		const currentTests = verifyBlock(revision.version, contract);
		if (currentTests.some((test) => test.status !== "passed") || !same(run.tests, currentTests)) status = "failed";
		else {
			status = "awaiting_approval";
			const card = cards.find((card) => card.id === run.review_request_id);
			if (card?.current && "purpose" in card && card.purpose === "rule_slot_review" && card.block_id === id
				&& card.version_sha256 === revision.version.version_sha256 && card.revision_id === revision.id
				&& card.run_id === run.id && same(card.version, revision.version)) {
				// A reported source fault outranks a text rejection: new wording cannot fix it, so no action is offered.
				if (Object.values(card.decisions).some((decision) => decision?.decision === "algorithm_error")) status = "algorithm_error";
				else if (Object.values(card.decisions).some((decision) => decision?.decision === "reject")) status = "rejected";
				else if (card.decisions.ambtenaar?.decision === "approve" && card.decisions.jurist?.decision === "approve") status = "ready";
			}
		}
	}
	return { id, status, revision, run };
}

function slotAction(live: boolean, status: SlotStatus, revision?: Revision) {
	const expected_revision_id = revision?.id ?? null;
	if (status === "missing") return { kind: "generate" as const, expected_revision_id, feedback_required: false };
	if (live && status === "rejected") return { kind: "revise" as const, expected_revision_id, feedback_required: true };
	if (status === "failed" || status === "unavailable") return { kind: "retry" as const, expected_revision_id, feedback_required: false };
	// A live text can be drafted again while it awaits approval or after it: the new version needs both approvals again.
	if (live && (status === "awaiting_approval" || status === "ready")) return { kind: "regenerate" as const, expected_revision_id, feedback_required: false };
	return null;
}

function view(key: BlockKey | Contract, status: SlotStatus, revision?: Revision, run?: Run) {
	const contract = "targets" in key ? key : undefined;
	const live = Boolean(contract?.authoring);
	return { applies_to: [...new Set((contract?.targets ?? revision?.version.targets ?? []).map(({ case: slug }) => slug))],
		authoring: live ? "live" as const : "pinned" as const, action: slotAction(live, status, revision), kind: "rule_slot" as const, block_id: blockId(key), rule_id: key.rule_id, slot_id: key.slot_id, status,
		revision_id: revision?.id ?? null, version_sha256: revision?.version.version_sha256 ?? null,
		sentences: revision?.version.sentences ?? [], targets: revision?.version.targets ?? [],
		tests: run?.tests ?? [], test_status: run?.status ?? (revision ? "pending" : "missing"),
		meaning_advisory: "unavailable", review_request_id: run?.review_request_id ?? null,
		// What a live draft was made from and asked for, and an indication of how hard the result reads: shown to the reviewer, never tested.
		inputs: contract?.authoring ? { public_clauses: contract.authoring.public_clauses, claims: contract.authoring.rows.map(({ id, claim }) => ({ id, claim })) } : null,
		level: revision?.level ?? null, readability: readability(revision?.version.sentences ?? []),
		// Shown to the reviewer so the text reads as each case's letter will; the approved version holds the placeholders only.
		bindings: Object.fromEntries((contract?.targets ?? []).map((target) => [target.case, target.bindings])) };
}

export function ruleSlotView(catalog: Catalog, store?: Store, cards: Cards = []) {
	return catalog.blocks.map((contract) => {
		const { status, revision, run } = resolveSlot(contract, store, cards);
		return view(contract, status, revision, run);
	});
}

// Only the upgrade test mounts the former two-step baseline tools.
export function preUpgradeBaselineTools(readCatalog: ReadCatalog) {
	const output = (value: unknown) => ({ output: [{ type: "text" as const, text: JSON.stringify(value) }] });
	const keyParameters = { rule_id: str(), slot_id: str() };
	const draft = defineTool({ name: "draft_piece", description: "Draft one known rule-slot block. Omit sentences to start from the unapproved baseline. It cannot affect a letter until passing tests and both independent role decisions.",
		parameters: obj({ ...keyParameters, sentences: opt(arr(obj({ id: str(), text: str(), source_ids: arr(str()) }))) }), replay: "safe",
		execute: async (args, api, context) => {
			const { rule_id, slot_id } = args;
			const contract = (await readCatalog()).blocks.find((row) => row.rule_id === rule_id && row.slot_id === slot_id);
			if (!contract) return output({ error: "unknown_block" });
			if (contract.authoring) return output({ error: "live_draft_required" });
			const sentences = args.sentences ?? contract.draft;
			if (!sentences?.length || sentences.length > 20 || sentences.some((row) => row.text.length < 1 || row.text.length > 800
				|| row.id.length > 64 || row.source_ids.length > 12 || row.source_ids.some((id) => id.length > 80))) return output({ error: "invalid_draft" });
			const version = blockVersion(contract, sentences);
			const id = blockId(contract);
			const result = await api.commit(async (tx) => {
				const store = await tx.doc(RuleSlots);
				const revision_id = `slot-draft:${api.taskId}`;
				const slot = store.blocks[id];
				const prior = slot?.revisions.find((row) => row.id === revision_id);
				if (prior) return prior.id === slot?.active ? view(contract, "pending", { ...copy(prior), runs: [] })
					: { error: "stale_revision" };
				const revision: Revision = { id: revision_id, version, runs: [] };
				if (slot) {
					slot.active = revision_id;
					slot.revisions.push(revision);
				} else store.blocks[id] = { active: revision_id, revisions: [revision] };
				await syncBlockReview(tx, id, null);
				for (const { case: slug } of version.targets) await appendTrailEvent(tx, slug, { id: revision_id, kind: "system",
					action: "piece_draft", block_id: id, revision_id, version_sha256: version.version_sha256,
					recorded_at_ms: api.now(), test_status: "pending", review_request_id: null });
				return view(contract, "pending", copy(revision));
			}, context);
			return output(result);
		},
	});
	const test = defineTool({ name: "test_piece", description: "Test a current rule-slot revision against the pinned baseline, citations and permitted placeholders; a pass opens two human review roles. No provider meaning verdict is claimed.",
		parameters: obj({ ...keyParameters, revision_id: str(), version_sha256: str() }), replay: "safe",
		execute: async (args, api, context) => {
			const catalog = await readCatalog().catch(() => null);
			const id = blockId(args);
			const contract = catalog?.blocks.find((row) => blockId(row) === id);
			const result = await api.commit(async (tx) => {
				const store = await tx.doc(RuleSlots);
				const revision = selected(store.blocks[id]);
				if (!revision) return { error: "draft_missing" };
				if (revision.id !== args.revision_id || revision.version.version_sha256 !== args.version_sha256) return { error: "stale_revision" };
				const run_id = `slot-test:${api.taskId}`;
				const previous = revision.runs.find((run) => run.id === run_id);
				if (previous) return view(args, previous.status === "passed" ? "awaiting_approval" : previous.status, copy(revision), copy(previous));
				const tests = contract ? verifyBlock(revision.version, contract) : [];
				const status = !contract ? "unavailable" : tests.every((receipt) => receipt.status === "passed") ? "passed" : "failed";
				const review_request_id = await syncBlockReview(tx, id, status === "passed" ?
					{ revision_id: revision.id, run_id, version: copy(revision.version) } : null);
				const run: Run = { id: run_id, status, tests, review_request_id };
				revision.runs.push(run);
				for (const { case: slug } of revision.version.targets) await appendTrailEvent(tx, slug, { id: run_id, kind: "system",
					action: "piece_test", block_id: id, revision_id: revision.id, version_sha256: args.version_sha256,
					recorded_at_ms: api.now(), test_status: status, review_request_id });
				return view(args, status === "passed" ? "awaiting_approval" : status, copy(revision), copy(run));
			}, context);
			return output(result);
		},
	});
	return defineExtension({ name: "pieces", tools: [draft, test] });
}

export type GenerationInput = { block_id: string; expected_revision_id: string | null; feedback?: { wording: Wording }; level?: Level };
export type GenerationAccess = {
	read: () => Promise<{ store?: Store; cards: Cards }>;
	commit: <T>(change: (tx: Tx) => Promise<T>) => Promise<T>;
	id: string;
	now: () => number;
};
export const generationError = (status: number, error: string) => ({ status, payload: { error } });

export function parseGeneration(value: unknown): GenerationInput | null {
	if (!value || typeof value !== "object" || Array.isArray(value)) return null;
	const row = value as Record<string, unknown>;
	if (Object.keys(row).some((key) => !["block_id", "expected_revision_id", "feedback", "level"].includes(key))
		|| !(row.level === undefined || isLevel(row.level))
		|| typeof row.block_id !== "string" || !/^[a-z0-9_-]+\/[a-z0-9_-]+$/.test(row.block_id) || row.block_id.length > 140
		|| !(row.expected_revision_id === null || (typeof row.expected_revision_id === "string" && row.expected_revision_id.length <= 200))) return null;
	if (row.feedback !== undefined && (!row.feedback || typeof row.feedback !== "object" || Array.isArray(row.feedback)
		|| Object.keys(row.feedback).length !== 1 || !("wording" in row.feedback) || !isWording(row.feedback.wording))) return null;
	return row as GenerationInput;
}

// One operation for the button and the assistant. Provider work is outside the durable commit;
// revision, receipt, cards and trail publish together, after checking the current revision again.
export function generateRuleSlot(readCatalog: ReadCatalog, authorDraft: AuthorDraft) {
	const inFlight = new Set<string>();
	return async (input: GenerationInput, access: GenerationAccess) => {
		const { block_id: id } = input;
		if (inFlight.has(id)) return generationError(409, "generation_in_progress");
		inFlight.add(id);
		try {
			const catalog = await readCatalog().catch(() => null);
			if (!catalog) return generationError(503, "draft_unavailable");
			const contract = catalog.blocks.find((row) => blockId(row) === id);
			if (!contract) return generationError(400, "invalid_input");
			const { store, cards } = await access.read();
			const before = resolveSlot(contract, store, cards);
			if (input.expected_revision_id !== (before.revision?.id ?? null)) return generationError(409, "stale_revision");
			const action = slotAction(Boolean(contract.authoring), before.status, before.revision);
			if (!action) return generationError(409, "action_not_allowed");
			if (action.feedback_required && !input.feedback) return generationError(400, "feedback_required");
			if (!action.feedback_required && input.feedback && action.kind !== "regenerate") return generationError(400, "invalid_input");
			if (!contract.authoring && input.level) return generationError(400, "invalid_input");
			const wording = input.feedback?.wording ?? before.revision?.wording;
			const level = contract.authoring ? input.level ?? before.revision?.level : undefined;
			let sentences = contract.draft;
			if (contract.authoring) {
				let raw: string;
				try { raw = await authorDraft(authoringRequest(contract.authoring, wording, level)); }
				catch { return generationError(503, "draft_unavailable"); }
				sentences = authoredSentences(raw, contract.authoring) ?? undefined;
				if (!sentences) return generationError(503, "unsupported_draft_format");
				if (cards.some((card) => "purpose" in card && card.purpose === "rule_slot_review" && card.block_id === id
					&& Object.values(card.decisions).some((decision) => decision?.decision === "reject")
					&& same(sentences, card.version.sentences))) return generationError(422, "unchanged_wording");
				if (action.kind === "regenerate" && same(sentences, before.revision?.version.sentences)) return generationError(422, "unchanged_wording");
			}
			if (!sentences) return generationError(503, "draft_unavailable");
			const version = blockVersion(contract, sentences);
			if (contract.authoring) {
				const fresh = (await readCatalog().catch(() => null))?.blocks.find((row) => blockId(row) === id);
				if (!fresh || !same(version, blockVersion(fresh, sentences))) return generationError(503, "draft_unavailable");
			}
			const tests = verifyBlock(version, contract);
			const status = tests.every((test) => test.status === "passed") ? "passed" : "failed";
			return await access.commit(async (tx) => {
				const state = await tx.doc(RuleSlots);
				const slot = state.blocks[id];
				const current = selected(slot);
				if ((current?.id ?? null) !== input.expected_revision_id || current?.runs.at(-1)?.id !== before.run?.id)
					return generationError(409, "stale_revision");
				const revision_id = `slot-draft:${access.id}`;
				const run_id = `slot-test:${access.id}`;
				const review_request_id = await syncBlockReview(tx, id, status === "passed" ? { revision_id, run_id, version } : null);
				const run: Run = { id: run_id, status, tests, review_request_id };
				const revision: Revision = { id: revision_id, version, runs: [run], ...(wording ? { wording } : {}), ...(level ? { level } : {}) };
				if (slot) { slot.active = revision_id; slot.revisions.push(revision); }
				else state.blocks[id] = { active: revision_id, revisions: [revision] };
				const recorded_at_ms = access.now();
				for (const { case: slug } of version.targets) {
					await appendTrailEvent(tx, slug, { id: revision_id, kind: "system", action: "piece_draft", block_id: id, revision_id,
						version_sha256: version.version_sha256, recorded_at_ms, test_status: "pending", review_request_id: null,
						...(contract.authoring ? { draft_origin: "live_public_clause" as const } : {}), ...(wording ? { wording } : {}), ...(level ? { level } : {}) });
					await appendTrailEvent(tx, slug, { id: run_id, kind: "system", action: "piece_test", block_id: id, revision_id,
						version_sha256: version.version_sha256, recorded_at_ms, test_status: status, review_request_id });
				}
				return { status: 200, payload: view(contract, status === "passed" ? "awaiting_approval" : "failed", copy(revision), copy(run)) };
			});
		} finally { inFlight.delete(id); }
	};
}

export type ResetAccess = Pick<GenerationAccess, "commit" | "id" | "now">;
// The reset in the settings menu: every block the case needs goes back to "missing". Their cards stay on record but stop
// being current, and the trail of every case that uses a block says so. Only a person at the workbench can ask for it.
export function resetCaseSlots(readCatalog: ReadCatalog) {
	return async (slug: string, access: ResetAccess) => {
		const catalog = await readCatalog().catch(() => null);
		if (!catalog) return generationError(503, "reset_unavailable");
		const profile = catalog.profiles.find((row) => row.case === slug);
		if (!profile) return generationError(400, "invalid_input");
		return access.commit(async (tx) => {
			const state = await tx.doc(RuleSlots);
			const reset: string[] = [];
			for (const id of profile.keys.map(blockId)) {
				if (!state.blocks[id]) continue;
				delete state.blocks[id];
				await syncBlockReview(tx, id, null);
				const users = catalog.blocks.find((block) => blockId(block) === id)?.targets.map((target) => target.case) ?? [slug];
				for (const user of new Set(users)) await appendTrailEvent(tx, user, { id: `slot-reset:${access.id}:${id}`, kind: "system",
					action: "piece_reset", block_id: id, recorded_at_ms: access.now() });
				reset.push(id);
			}
			return { status: 200, payload: { case: slug, reset } };
		});
	};
}

export function generateSlotExtension(generate: ReturnType<typeof generateRuleSlot>) {
	return defineExtension({ name: "pieces", tools: [defineTool({ name: "generate_piece",
		description: "On request, draft and automatically test a case's missing or retryable block through the same operation as the workbench. Only when the person explicitly asks, it also drafts a live block again that awaits approval or is approved: that block then leaves the letter until both roles approve the new version. Only a human records decisions. Supply wording feedback only after a confirmed live-text rejection or with such a redraft.",
		parameters: obj({ block_id: str(), expected_revision_id: opt(str()), feedback: opt(obj({ wording: str() })), level: opt(str()) }),
		execute: async (args, api, context) => {
			const input = parseGeneration({ block_id: args.block_id, expected_revision_id: args.expected_revision_id ?? null, feedback: args.feedback, level: args.level });
			const result = input ? await generate(input, {
				read: async () => ({ store: await api.snapshot(RuleSlots, context), cards: approvalView(await api.snapshot(Approvals, context)).requests }),
				commit: (change) => api.commit(change, context), id: String(api.taskId), now: () => api.now(),
			}) : generationError(400, "invalid_input");
			return { output: [{ type: "text", text: JSON.stringify(result.payload) }] };
		},
	})] });
}
