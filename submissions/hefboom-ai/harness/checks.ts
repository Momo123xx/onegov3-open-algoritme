// SPDX-License-Identifier: Apache-2.0
import { defineDocFamily, defineExtension, defineTool, section, type JsonObject } from "@earendil-works/pi-durable";
import { obj } from "@earendil-works/pi-schema";
import { syncCheckReview, type CheckReceipt, type CheckSubject } from "./approvals.ts";
import { appendTrailEvent } from "./trail.ts";

export type CheckResult = JsonObject & CheckSubject & CheckReceipt & {
	evidence: string;
	render_eligible: false;
};
type Recorded = CheckResult & { id: string; recorded_at_ms: number; review_request_id: string | null };
export const CheckRuns = defineDocFamily<{ records: Recorded[] }, null>({
	kind: "bode.check_runs", version: 1, scope: "session", family: true,
	initial: () => ({ records: [] }), checkpointWhen: (_value, _ops, info) => info.deltasSinceBase >= 100,
});

export function checksExtension(checkFixedProbe: () => Promise<CheckResult>) {
	const check = defineTool({
		name: "check_meaning",
		description: "Show the locked meaning check for the fixed fictional proof. No arbitrary text or case data is sent; an unavailable or inconclusive check opens both human review cards and never approves a letter.",
		parameters: obj({}), replay: "safe",
		execute: async (_args, api, context) => {
			const result = await checkFixedProbe();
			if (!["pass", "person", "unavailable"].includes(result.status) || result.render_eligible !== false
				|| !Number.isSafeInteger(result.attempts) || result.attempts < 0
				|| !/^[a-z][a-z0-9-]*$/.test(result.case) || !/^[a-f0-9]{64}$/.test(result.version_sha256)
				|| result.evidence === "offline_fixture") throw new Error("No trusted evaluation result");
			const id = `check-run:${api.taskId}`;
			const recorded = await api.commit(async (tx) => {
				const collection = await tx.doc(CheckRuns, result.case, null);
				const prior = collection.records.find((record) => record.id === id);
				if (prior) return JSON.parse(JSON.stringify(prior)) as Recorded;
				const review = await syncCheckReview(tx, result);
				const record = { ...result, id, recorded_at_ms: api.now(), review_request_id: review };
				collection.records.push(record);
				await appendTrailEvent(tx, result.case, { id, kind: "system", action: "meaning_check",
					recorded_at_ms: record.recorded_at_ms, version_sha256: result.version_sha256, check_status: result.status,
					review_request_id: review });
				return record;
			}, context);
			return { output: [{ type: "text" as const, text: JSON.stringify(recorded) }],
				details: { kind: "meaning_check", case: result.case, status: recorded.status, review_request_id: recorded.review_request_id } };
		},
	});
	return defineExtension({ name: "checks", tools: [check], sections: [section("checks_scope", () =>
		"Report the meaning check as recorded. Unavailable or uncertain is not a failed approval and is never a passed test. Human review does not change a test result or authorize any demo letter content.", { tag: false })] });
}
