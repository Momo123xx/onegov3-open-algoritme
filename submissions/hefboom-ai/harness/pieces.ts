// SPDX-License-Identifier: Apache-2.0
import { createHash } from "node:crypto";
import { defineDoc, defineExtension, defineTool, section } from "@earendil-works/pi-durable";
import { arr, obj, opt, str } from "@earendil-works/pi-schema";
import { approvalView, syncPieceReview, type PieceSentence, type PieceSource, type PieceSubject } from "./approvals.ts";
import { appendTrailEvent } from "./trail.ts";

type BoundSource = { case: "nathan"; fictional: true; rule_id: string; level: "B1"; outcome: string;
	source_version: string; source: PieceSource; review_sample: PieceSentence[]; review_sample_classification: "source_review_only" };
type TestReceipt = { id: string; status: "passed" | "failed" | "unavailable"; reason: string; reference_only?: true };
type Revision = PieceSubject & { rule_id: string; outcome: string; level: "B1"; source_version: string;
	test_status: "pending" | "passed" | "failed" | "unavailable"; tests: TestReceipt[]; review_request_id: string | null;
	test_history: { run_id: string; recorded_at_ms: number; tests: TestReceipt[] }[] };

const requiredTests = ["bound_source_v1", "citation_coverage_v1"];
const digest = (text: string) => createHash("sha256").update(text).digest("hex");
const content = (value: Pick<Revision, "case" | "rule_id" | "outcome" | "level" | "source_version" | "sentences" | "required_tests">) =>
	JSON.stringify({ case: value.case, rule_id: value.rule_id, outcome: value.outcome, level: value.level,
		source_version: value.source_version, sentences: value.sentences, required_tests: value.required_tests });

export const Pieces = defineDoc<{ active: string | null; revisions: Revision[] }>({
	kind: "bode.pieces", version: 1, scope: "session", initial: () => ({ active: null, revisions: [] }),
	checkpointWhen: (_value, _ops, info) => info.deltasSinceBase >= 100,
});

const copy = <T,>(value: T): T => JSON.parse(JSON.stringify(value));
type PieceStore = Readonly<{ active: string | null; revisions: Revision[] }>;
type ApprovalCards = ReturnType<typeof approvalView>["requests"];
const activeRevision = (store?: PieceStore) => store?.revisions.find((revision) => revision.revision_id === store.active);
const view = ({ test_history: _history, ...revision }: Revision, approved = false) => ({ kind: "piece_in_test" as const, ...revision,
	render_eligible: approved, policy_status: "manual_verification" as const });
export function pieceView(store?: PieceStore, cards: ApprovalCards = []) {
	const active = activeRevision(store);
	return active ? [view(active, Boolean(approvedPiece(store, cards)))] : [];
}

export function approvedPiece(store: PieceStore | undefined, cards: ApprovalCards) {
	const item = activeRevision(store);
	if (!item || item.case !== "nathan" || item.test_status !== "passed" || !item.review_request_id
		|| !same(item.required_tests, requiredTests) || digest(content(item)) !== item.version_sha256
		|| !requiredTests.every((id) => item.tests.filter((test) => test.id === id).length === 1
			&& item.tests.some((test) => test.id === id && test.status === "passed" && !test.reference_only))) return null;
	const card = cards.find((entry) => entry.id === item.review_request_id);
	if (!card || !card.current || !("purpose" in card) || card.purpose !== "piece_review"
		|| card.case !== item.case || card.revision_id !== item.revision_id || card.version_sha256 !== item.version_sha256
		|| card.text !== item.sentences.map(({ text }) => text).join(" ")
		|| !same(card.required_tests, item.required_tests) || !same(card.sentences, item.sentences) || !same(card.source, item.source)
		|| card.decisions.ambtenaar?.decision !== "approve" || card.decisions.jurist?.decision !== "approve") return null;
	return copy({ case: item.case, revision_id: item.revision_id, version_sha256: item.version_sha256,
		review_request_id: item.review_request_id, source: item.source, sentences: item.sentences });
}
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

function citationsMatch(sentences: PieceSentence[], source: PieceSource) {
	return sentences.length >= 1 && sentences.length <= 8 && sentences.every((sentence) =>
		typeof sentence.text === "string" && sentence.text.trim().length > 0 && sentence.text.length <= 500
		&& sentence.source_ids.length >= 1 && sentence.source_ids.length <= 8
		&& new Set(sentence.source_ids).size === sentence.source_ids.length
		&& sentence.source_ids.every((id) => Object.hasOwn(source.catalog, id)));
}

function checkRevision(revision: Revision, source: BoundSource | null): TestReceipt[] {
	const sourceBound = source && source.case === revision.case && source.fictional === true
		&& source.source_version === revision.source_version && source.rule_id === revision.rule_id
		&& source.outcome === revision.outcome && source.level === revision.level
		&& JSON.stringify(source.source) === JSON.stringify(revision.source)
		&& digest(content(revision)) === revision.version_sha256;
	const citations = source && citationsMatch(revision.sentences, source.source)
		&& same(revision.sentences.map((sentence) => [...sentence.source_ids].sort()),
			source.review_sample.map((sentence) => [...sentence.source_ids].sort()));
	const matches = source && same(revision.sentences, source.review_sample);
	return [
		{ id: "bound_source_v1", status: source ? sourceBound ? "passed" : "failed" : "unavailable",
			reason: source ? sourceBound ? "pinned_fictional_input_verified" : "source_or_revision_changed" : "pinned_input_unavailable" },
		{ id: "citation_coverage_v1", status: source ? citations ? "passed" : "failed" : "unavailable",
			reason: source ? citations ? "required_refs_resolve_for_each_sentence_slot" : "citation_mismatch" : "catalog_unavailable" },
		{ id: "review_sample_match", status: source ? matches ? "passed" : "failed" : "unavailable", reference_only: true,
			reason: source ? matches ? "matches_source_review_sample_only" : "differs_from_review_sample" : "review_sample_unavailable" },
		{ id: "meaning_advisory", status: "unavailable", reason: "not_run_no_authorized_transport", reference_only: true },
	];
}

export async function readApprovedPiece(store: PieceStore | undefined, cards: ApprovalCards, readSource: () => Promise<BoundSource>) {
	const approved = approvedPiece(store, cards);
	const item = activeRevision(store);
	if (!approved || !item) return null;
	const liveSource = await readSource().catch(() => null);
	return checkRevision(item, liveSource).filter((test) => !test.reference_only).every((test) => test.status === "passed") ? approved : null;
}

export function piecesExtension(readSource: () => Promise<BoundSource>) {
	const output = (value: unknown) => ({ output: [{ type: "text" as const, text: JSON.stringify(value) }] });
	const draft = defineTool({ name: "draft_piece", description: "Open a Nathan draft with the fixed fictional source. With no sentences, use the source-reviewed practice sample; neither path writes a resident letter. Draft sentences may cite only Nathan source IDs.",
		parameters: obj({ sentences: opt(arr(obj({ text: str(), source_ids: arr(str()) }))) }), replay: "safe",
		execute: async (args, api, context) => {
			const source = await readSource();
			const sentences = (args.sentences ?? source.review_sample).map(({ text, source_ids }) => ({ text, source_ids: [...source_ids] }));
			if (source.case !== "nathan" || source.fictional !== true || !citationsMatch(sentences, source.source)) throw new Error("Draft requires exact citations from the fictional source catalog");
			const base = { case: source.case, rule_id: source.rule_id, outcome: source.outcome, level: source.level,
				source_version: source.source_version, source: source.source, sentences, required_tests: [...requiredTests] };
			const version = digest(content(base));
			const revision_id = `draft:${api.taskId}`;
			const item = await api.commit(async (tx) => {
				const doc = await tx.doc(Pieces);
				const prior = doc.revisions.find((revision) => revision.revision_id === revision_id)
					?? doc.revisions.find((revision) => revision.revision_id === doc.active && revision.version_sha256 === version);
				if (prior) return copy(prior);
				const revision: Revision = { ...base, version_sha256: version, revision_id,
					text: sentences.map(({ text }) => text).join(" "), test_status: "pending", tests: [], test_history: [], review_request_id: null };
				doc.active = revision_id;
				doc.revisions.push(revision);
				await syncPieceReview(tx, revision, null);
				await appendTrailEvent(tx, revision.case, { id: revision_id, kind: "system", action: "piece_draft", revision_id,
					version_sha256: version, recorded_at_ms: api.now(), test_status: "pending", review_request_id: null });
				return revision;
			}, context);
			return output(view(item));
		},
	});
	const test = defineTool({ name: "test_piece", description: "Test the exact Nathan revision from draft_piece. Reports deterministic checks and optional meaning separately. Two manual reviews open only if required checks pass. A test does not authorize a letter.",
		parameters: obj({ revision_id: str(), version_sha256: str() }), replay: "safe",
		execute: async (args, api, context) => {
			const source = await readSource().catch(() => null);
			const item = await api.commit(async (tx) => {
				const doc = await tx.doc(Pieces);
				const revision = doc.revisions.find((row) => row.revision_id === doc.active);
				if (!revision) return { error: "draft_missing", render_eligible: false };
				if (args.revision_id !== revision.revision_id || args.version_sha256 !== revision.version_sha256) {
					return { error: "stale_revision", render_eligible: false };
				}
				const run_id = `piece-test:${api.taskId}`;
				revision.test_history ??= [];
				if (revision.test_history.some((run) => run.run_id === run_id)) return view(copy(revision));
				if (!same(revision.required_tests, requiredTests)) return { error: "policy_changed_redraft_required", render_eligible: false };
				const tests = checkRevision(revision, source);
				const recorded_at_ms = api.now();
				revision.test_history.push({ run_id, recorded_at_ms, tests: copy(tests) });
				revision.tests = tests;
				const required = tests.filter((receipt) => !receipt.reference_only);
				revision.test_status = required.some((receipt) => receipt.status === "failed") ? "failed"
					: required.every((receipt) => receipt.status === "passed") ? "passed" : "unavailable";
				revision.review_request_id = await syncPieceReview(tx, copy(revision), revision.test_status === "passed" ? run_id : null);
				await appendTrailEvent(tx, revision.case, { id: run_id, kind: "system", action: "piece_test",
					revision_id: revision.revision_id, version_sha256: revision.version_sha256, recorded_at_ms,
					test_status: revision.test_status, review_request_id: revision.review_request_id });
				return view(copy(revision));
			}, context);
			return output(item);
		},
	});
	return defineExtension({ name: "pieces", tools: [draft, test], sections: [section("piece_scope", () =>
		"Deterministic tests check source binding and citation coverage, not meaning. The optional meaning check was not run and is unavailable. Ambtenaar and jurist must each verify the exact text against its pinned sources before they approve. Only the renderer determines eligibility.", { tag: false })] });
}
