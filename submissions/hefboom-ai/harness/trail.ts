// SPDX-License-Identifier: Apache-2.0
import { defineDocFamily, defineExtension, defineTool, section, type Tx } from "@earendil-works/pi-durable";
import { obj, str } from "@earendil-works/pi-schema";

type EventBase = { id: string; recorded_at_ms: number };
export type SystemTrailEvent = EventBase & {
	kind: "system";
	action: "letter_prepared" | "letter_refused";
	case_sha256: string;
	audit_sha256: string;
};
export type HumanTrailEvent = EventBase & {
	kind: "human_decision";
	request_id: string;
	version_sha256: string;
	role: "ambtenaar" | "jurist";
	decision: "approve" | "reject" | "algorithm_error";
	source_id?: string;
	demo_only?: true;
	block_id?: string;
	revision_id?: string;
};
export type CheckTrailEvent = EventBase & {
	kind: "system";
	action: "meaning_check";
	version_sha256: string;
	check_status: "pass" | "person" | "unavailable";
	review_request_id: string | null;
};
type PieceTrailEvent = EventBase & {
	kind: "system";
	action: "piece_draft" | "piece_test";
	version_sha256: string;
	revision_id: string;
	test_status: "pending" | "passed" | "failed" | "unavailable";
	review_request_id: string | null;
	block_id?: string;
	draft_origin?: "live_public_clause";
	wording?: "shorter" | "simpler" | "clearer_source" | "less_formal";
	level?: "A2" | "B1" | "B2";
};
type AssemblyTrailEvent = EventBase & { kind: "system"; action: "assembly_blocked" | "assembly_ready";
	blockers: { slot_id: string; block_key: string; status: string }[]; assembly_sha256: string | null };
type ResetTrailEvent = EventBase & { kind: "system"; action: "piece_reset"; block_id: string };
export type TrailEvent = SystemTrailEvent | CheckTrailEvent | PieceTrailEvent | HumanTrailEvent | AssemblyTrailEvent | ResetTrailEvent;
export const CaseTrail = defineDocFamily<{ events: TrailEvent[] }, null>({
	kind: "bode.case_trail",
	version: 1,
	scope: "session",
	family: true,
	initial: () => ({ events: [] }),
	checkpointWhen: (_value, _ops, info) => info.deltasSinceBase >= 100,
});

// Host boundary only: never expose an append tool. Approval routes must validate the
// human action first, then append in the same durable commit as their own decision.
export async function appendTrailEvent(tx: Tx, caseId: string, event: TrailEvent) {
	const trail = await tx.doc(CaseTrail, caseId, null);
	if (!trail.events.some((stored) => stored.id === event.id)) trail.events.push(event);
}

type TrailInput = {
	case: string;
	status: "available" | "not_produced";
	input: null | { artifacts: { case?: { sha256: string }; audit?: { sha256: string } } };
};

export async function recordLetterAction(tx: Tx, evidence: TrailInput, id: string, now: number, prepared: boolean) {
	const { case: caseArtifact, audit } = evidence.input?.artifacts ?? {};
	if (evidence.status !== "available" || !caseArtifact || !audit) throw new Error("Letter provenance unavailable");
	await appendTrailEvent(tx, evidence.case, {
		id: `letter:${id}`, kind: "system", recorded_at_ms: now,
		action: prepared ? "letter_prepared" : "letter_refused",
		case_sha256: caseArtifact.sha256, audit_sha256: audit.sha256,
	});
}

type ReadInput = (caseId: string) => Promise<TrailInput>;
type ReadEvents = (caseId: string) => Promise<readonly TrailEvent[] | undefined>;

export async function readCaseTrail(caseId: string, readInput: ReadInput, readEvents: ReadEvents) {
	const input = await readInput(caseId);
	const events = await readEvents(caseId) ?? [];
	return { ...input,
		system_actions: events.filter((event) => event.kind === "system"),
		human_decisions: events.filter((event) => event.kind === "human_decision"),
	};
}

export function trailRoute(known: (caseId: string) => boolean, readInput: ReadInput, readEvents: ReadEvents) {
	return async (method: string | undefined, url: string | undefined) => {
		if (!url || !/^\/api\/trail(?:\?|$)/.test(url)) return undefined;
		if (method !== "GET") return { status: 405, body: { error: "method" } };
		const query = url.indexOf("?");
		const params = new URLSearchParams(query < 0 ? "" : url.slice(query + 1));
		const caseId = params.get("case");
		if (!caseId || [...params.keys()].length !== 1) return { status: 400, body: { error: "case_required" } };
		if (!known(caseId)) return { status: 404, body: { error: "unknown_case" } };
		try {
			return { status: 200, body: await readCaseTrail(caseId, readInput, readEvents) };
		} catch {
			return { status: 500, body: { error: "trail_unavailable" } };
		}
	};
}

export function trailExtension(readInput: ReadInput) {
	const readTrail = defineTool({
		name: "read_trail",
		description: "Read the provenance and recorded actions for one fictional case: input, pinned rule, system actions and actual human decisions. A fictional notice is evidence, not a human action in this workbench.",
		parameters: obj({ case: str() }),
		replay: "safe",
		execute: async ({ case: caseId }, api, context) => {
			const result = await readCaseTrail(caseId, readInput, async (key) => (await api.snapshot(CaseTrail, key, context))?.events);
			return { output: [{ type: "text" as const, text: JSON.stringify(result) }],
				details: { kind: "case_trail", case: caseId } };
		},
	});
	return defineExtension({ name: "trail", tools: [readTrail], sections: [section("trail_scope", () =>
		"A decision from a fictional notice is fixture input. Only report a recorded human action when it is present in human_decisions. An empty list means none are recorded, not that someone rejected the case.", { tag: false })] });
}
