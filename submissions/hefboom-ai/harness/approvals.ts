// SPDX-License-Identifier: Apache-2.0
import { createHash } from "node:crypto";
import type { IncomingMessage } from "node:http";
import { defineDoc, defineExtension, defineTool, section, type Tx } from "@earendil-works/pi-durable";
import { obj } from "@earendil-works/pi-schema";
import { appendTrailEvent } from "./trail.ts";
import type { BlockVersion } from "./rule_slots.ts";

export const roles = ["ambtenaar", "jurist"] as const;
type Role = typeof roles[number];
// algorithm_error: the reviewer reports that one named source of the block is wrong; the text itself is not the issue.
type Choice = "approve" | "reject" | "algorithm_error";
type Decision = { decision: Choice; recorded_at_ms: number; source_id?: string };
type DemoSubject = { case: "mees"; text: string; demo_only: true; render_eligible: false };
export type CheckSource = { rule_id: string; urls: string[]; facts_sha256: string; checker_lock_sha256: string };
export type CheckSubject = { case: string; text: string; version_sha256: string; source: CheckSource };
export type CheckReceipt = { status: "pass" | "person" | "unavailable"; attempts: number };
// Old SQLite cards omit receipt fields; never infer a verdict from missing metadata.
type CheckApproval = CheckSubject & { demo_only: true; render_eligible: false; purpose: "meaning_check";
	check_status?: CheckReceipt["status"]; attempts?: number };
export type PieceSentence = { text: string; source_ids: string[] };
export type PieceSource = { fixture: string; commit: string; projection_sha256: string; catalog: Record<string, string> };
export type PieceSubject = { case: string; text: string; version_sha256: string; revision_id: string;
	source: PieceSource; sentences: PieceSentence[]; required_tests: string[] };
type PieceApproval = PieceSubject & { purpose: "piece_review"; demo_only: true; render_eligible: false };
export type BlockApproval = { purpose: "rule_slot_review"; case: string; block_id: string; revision_id: string; run_id: string;
	text: string; version: BlockVersion; demo_only: true; render_eligible: false };
type Request = (DemoSubject | CheckApproval | PieceApproval | BlockApproval) & { id: string; version_sha256: string; decisions: Record<Role, Decision | null> };
type ApprovalState = { requests: Request[]; current_checks?: Record<string, string>; current_pieces?: Record<string, string>;
	current_blocks?: Record<string, string> };
type DecisionInput = { request_id: string; version_sha256: string; decision: Choice; role: Role; source_id?: string };
type Receipt = { status: number; payload: { error: string } | { request: Request } };
type ApprovalView = { requests: (Request & { current: boolean })[] };

const digest = (text: string) => createHash("sha256").update(text).digest("hex");
const demo: DemoSubject = { case: "mees", text: "Met deze oefentekst probeert u de twee beoordelingskaarten uit.", demo_only: true, render_eligible: false };
const version = digest(JSON.stringify(demo));
const requestId = `demo-${version}`;

export const Approvals = defineDoc<ApprovalState>({
	kind: "bode.approvals",
	version: 1,
	scope: "session",
	initial: () => ({ requests: [] }),
	checkpointWhen: (_value, _ops, info) => info.deltasSinceBase >= 100,
});

function isCurrent(request: Request, store: Readonly<ApprovalState>) {
	if (!("purpose" in request)) return request.id === requestId;
	if (request.purpose === "meaning_check") return store.current_checks?.[request.case] === request.version_sha256;
	if (request.purpose === "rule_slot_review") return store.current_blocks?.[request.block_id] === request.id;
	return store.current_pieces?.[request.case] === request.id;
}

export function approvalView(document: Readonly<ApprovalState> | undefined): ApprovalView {
	return { requests: document ? document.requests.map((request) => ({ ...request, current: isCurrent(request, document) })) : [] };
}

export async function syncBlockReview(tx: Tx, block_id: string,
	proof: Pick<BlockApproval, "revision_id" | "run_id" | "version"> | null): Promise<string | null> {
	const store = await tx.doc(Approvals);
	store.current_blocks ??= {};
	if (!proof) {
		delete store.current_blocks[block_id];
		return null;
	}
	const version_sha256 = proof.version.version_sha256;
	const id = `block-${digest(JSON.stringify([block_id, proof.revision_id, proof.run_id, version_sha256]))}`;
	store.current_blocks[block_id] = id;
	if (!store.requests.some((request) => request.id === id)) {
		store.requests.push({ ...proof, id, block_id, version_sha256, case: proof.version.targets[0].case,
			text: proof.version.sentences.map((row) => row.text).join(" "), purpose: "rule_slot_review",
			demo_only: true, render_eligible: false, decisions: { ambtenaar: null, jurist: null } });
	}
	return id;
}

export async function syncPieceReview(tx: Tx, subject: PieceSubject, verified_run_id: string | null): Promise<string | null> {
	const store = await tx.doc(Approvals);
	store.current_pieces ??= {};
	if (!verified_run_id) {
		delete store.current_pieces[subject.case];
		return null;
	}
	const id = `piece-${digest(`${subject.revision_id}:${subject.version_sha256}:${verified_run_id}`)}`;
	store.current_pieces[subject.case] = id;
	if (!store.requests.some((request) => request.id === id)) {
		const { case: key, text, source, sentences, revision_id, version_sha256, required_tests } = subject;
		store.requests.push({ case: key, text, source, sentences, revision_id, version_sha256, required_tests,
			id, purpose: "piece_review", demo_only: true, render_eligible: false, decisions: { ambtenaar: null, jurist: null } });
	}
	return id;
}

// Internal only: the trusted checker supplies the bound version; no model-supplied version is used.
export async function syncCheckReview(tx: Tx, subject: CheckSubject & CheckReceipt): Promise<string | null> {
	const store = await tx.doc(Approvals);
	store.current_checks ??= {};
	store.current_checks[subject.case] = subject.version_sha256;
	if (subject.status === "pass") return null;
	const id = `check-${subject.version_sha256}`;
	if (!store.requests.some((request) => request.id === id)) {
		store.requests.push({ case: subject.case, text: subject.text, source: subject.source, version_sha256: subject.version_sha256,
			id, purpose: "meaning_check", check_status: subject.status, attempts: subject.attempts,
			demo_only: true, render_eligible: false, decisions: { ambtenaar: null, jurist: null } });
	}
	return id;
}

async function requestDemo(tx: Tx) {
	const { requests } = await tx.doc(Approvals);
	const existing = requests.find((request) => request.id === requestId);
	if (existing) return JSON.parse(JSON.stringify(existing)) as Request;
	const request = { ...demo, id: requestId, version_sha256: version, decisions: { ambtenaar: null, jurist: null } };
	requests.push(request);
	return request;
}

const fail = (status: number, error: string): Receipt => ({ status, payload: { error } });

async function recordDecision(tx: Tx, role: Role, input: DecisionInput, now: number): Promise<Receipt> {
	const store = await tx.doc(Approvals);
	const request = store.requests.find((item) => item.id === input.request_id);
	if (!request) return fail(404, "unknown_request");
	if (!isCurrent(request, store) || input.version_sha256 !== request.version_sha256) return fail(409, "stale_version");
	const block = "purpose" in request && request.purpose === "rule_slot_review" ? request : null;
	const source = input.decision === "algorithm_error" ? { source_id: input.source_id! } : {};
	if (source.source_id && !block?.version.targets.some((target) => Object.hasOwn(target.sources, source.source_id))) return fail(400, "invalid_decision");
	const previous = request.decisions[role];
	if (previous && (previous.decision !== input.decision || previous.source_id !== source.source_id)) return fail(409, "decision_recorded");
	if (!previous) {
		request.decisions[role] = { decision: input.decision, recorded_at_ms: now, ...source };
		const cases = block ? [...new Set(block.version.targets.map((target) => target.case))] : [request.case];
		for (const key of cases) await appendTrailEvent(tx, key, {
			id: `approval:${request.id}:${role}`, kind: "human_decision", recorded_at_ms: now,
			request_id: request.id, version_sha256: request.version_sha256, role, decision: input.decision, demo_only: true,
			...(block ? { block_id: block.block_id, revision_id: block.revision_id } : {}), ...source,
		});
	}
	return { status: 200, payload: { request: JSON.parse(JSON.stringify(request)) as Request } };
}

// The role is the card the person decided on. This is a demo: nothing checks who they are.
const path = "/api/approvals/decision";
export function approvalDecisionHandler(
	origin: string,
	commit: (change: (tx: Tx) => Promise<Receipt>) => Promise<Receipt>, now = Date.now,
) {
	return async (request: IncomingMessage): Promise<Receipt | undefined> => {
		if (request.url !== path) return undefined;
		if (request.method !== "POST") return fail(405, "method");
		if (request.headers.origin !== origin) return fail(403, "origin");
		if (request.headers["content-type"]?.split(";")[0].trim().toLowerCase() !== "application/json") {
			return fail(415, "content_type");
		}
		let raw = "";
		let data;
		try {
			for await (const chunk of request.iterator({ destroyOnReturn: false })) {
				raw += String(chunk);
				if (Buffer.byteLength(raw) > 1024) return fail(413, "body_size");
			}
			data = JSON.parse(raw);
		} catch {
			return fail(400, "invalid_decision");
		}
		const report = data?.decision === "algorithm_error";
		if (!data || typeof data !== "object"
			|| Object.keys(data).sort().join(",") !== (report ? "decision,request_id,role,source_id,version_sha256" : "decision,request_id,role,version_sha256")
			|| !roles.includes(data.role)
			|| typeof data.request_id !== "string" || !/^(demo|check|piece|block)-[a-f0-9]{64}$/.test(data.request_id)
			|| typeof data.version_sha256 !== "string" || !/^[a-f0-9]{64}$/.test(data.version_sha256)
			|| (report ? typeof data.source_id !== "string" || !data.source_id : data.decision !== "approve" && data.decision !== "reject")) return fail(400, "invalid_decision");
		try {
			return await commit((tx) => recordDecision(tx, data.role, data, now()));
		} catch {
			return fail(500, "decision_not_confirmed");
		}
	};
}

export function approvalsExtension() {
	const output = (value: unknown) => ({ output: [{ type: "text" as const, text: JSON.stringify(value) }] });
	return defineExtension({ name: "approvals", tools: [
		defineTool({ name: "request_approval", description: "Open both demo role cards for the fixed fictional practice text. This never makes a text eligible for a letter.",
			parameters: obj({}), replay: "safe", execute: async (_args, api, context) => output(await api.commit(requestDemo, context)) }),
		defineTool({ name: "read_approval", description: "Read the existing demo approval cards and their recorded decisions.", parameters: obj({}), replay: "safe",
			execute: async (_args, api, context) => output((await api.snapshot(Approvals, context))?.requests ?? []) }),
	], sections: [section("approval_scope", () => "You may request or read both approval cards, never answer a card. Demo card decisions cannot make text eligible for a resident letter.", { tag: false })] });
}
