// SPDX-License-Identifier: Apache-2.0
import { createHash } from "node:crypto";
import type { AuthoringPolicy } from "./rule_slot_authoring.ts";

export type Sentence = { id: string; text: string; source_ids: string[] };
export type Citation = { label: string; detail: string; url?: string };
export type Binding = "subject" | "legal_parents" | "missing_consent_holder" | "sole_holder";
export type BlockKey = { rule_id: string; slot_id: string };
export type Target = { case: string; rule_id: string; outcome: string; stage: string; fixture_id: string;
	commit: string; case_sha256: string; slot_id: string; answer_ids: string[];
	bindings: Partial<Record<Binding, string>>; sources: Record<string, Citation>; sentences: Sentence[] };
export type Contract = BlockKey & { targets: Target[]; draft?: Sentence[]; authoring?: AuthoringPolicy };
export type BlockVersion = { key: BlockKey; sentences: Sentence[]; policy: string; targets: TargetPolicy[]; version_sha256: string };
export type TargetPolicy = Omit<Target, "sentences" | "bindings"> & { binding_ids: string[]; sentence_refs: { id: string; source_ids: string[] }[] };
export const POLICY = "rule-slot-v1:literal-placeholders,pinned-targets,exact-sentence-citations";
export const blockId = ({ rule_id, slot_id }: BlockKey) => `${rule_id}/${slot_id}`;
const tokens: ReadonlySet<string> = new Set<Binding>(["subject", "legal_parents", "missing_consent_holder", "sole_holder"]);
const canonical = (x: unknown): string => x === null || typeof x !== "object" ? JSON.stringify(x)
	: Array.isArray(x) ? `[${x.map(canonical).join(",")}]`
	: `{${Object.keys(x).sort().map((key) => `${JSON.stringify(key)}:${canonical((x as Record<string, unknown>)[key])}`).join(",")}}`;
export const ruleSlotDigest = (value: unknown) => createHash("sha256").update(canonical(value)).digest("hex");

export function bindSentence(template: string, values: Target["bindings"]): string {
	const fragments = template.split(/(\{[^{}]*\})/);
	return fragments.map((fragment, index) => {
		if (index % 2 === 0) {
			if (/[{}]/.test(fragment)) throw new Error("malformed_placeholder");
			return fragment;
		}
		const token = fragment.slice(1, -1);
		if (!tokens.has(token) || !Object.hasOwn(values, token)) throw new Error("unknown_placeholder");
		const value = values[token as Binding];
		if (typeof value !== "string" || value.length > 160 || !/^\p{L}[\p{L}\p{M}'’ .-]*$/u.test(value) || value.trim() !== value) {
			throw new Error("invalid_binding");
		}
		return value;
	}).join("");
}

function policyTargets(contract: Contract): TargetPolicy[] {
	return contract.targets.map(({ sentences, bindings, ...provenance }) => ({ ...provenance,
		binding_ids: Object.keys(bindings).sort(), sentence_refs: sentences.map(({ id, source_ids }) => ({ id, source_ids })) }));
}

export function blockVersion(contract: Contract, sentences: Sentence[]): BlockVersion {
	const bare = { key: { rule_id: contract.rule_id, slot_id: contract.slot_id },
		policy: contract.authoring ? `${contract.authoring.id}:${ruleSlotDigest(contract.authoring)}` : POLICY,
		sentences: sentences.map(({ id, text, source_ids }) => ({ id, text, source_ids: [...source_ids] })), targets: policyTargets(contract) };
	return { ...bare, version_sha256: ruleSlotDigest(bare) };
}

export type BlockTest = { id: string; status: "passed" | "failed"; reason: string };
// This syntactic restriction protects the binding seam, not the meaning of Dutch prose.
// Allow any sentence opening and generic register terms, not digits or capitalised names after the first word.
function plainUnboundProse(text: string) {
	const literal = text.normalize("NFKC").replace(/\{[^{}]*\}/g, "dit").replace(/\b(?:BRP|Gezagsregister)\b/g, "register");
	return /^\p{Lu}[\p{Ll}\p{M} ,;’'\-]+\.$/u.test(literal)
		&& !/\b(?:nul|twee|drie|vier|vijf|zes|zeven|acht|negen|tien|januari|februari|maart|april|mei|juni|juli|augustus|september|oktober|november|december)\b/iu.test(literal);
}

const sameRefs = (a: readonly string[], b: readonly string[]) => a.length === b.length && a.every((ref, i) => ref === b[i]);
const receipt = (id: string, truth: boolean, reason: string): BlockTest => ({ id, status: truth ? "passed" : "failed", reason });
export function verifyBlock(version: BlockVersion, contract: Contract): BlockTest[] {
	const fresh = blockVersion(contract, version.sentences);
	const provenance = contract.targets.length > 0 && ruleSlotDigest(version) === ruleSlotDigest(fresh);
	let citations = provenance;
	if (contract.authoring) {
		const rows = contract.authoring.rows;
		const matches = version.sentences.length === rows.length && version.sentences.every((sentence, index) => {
			const row = rows[index];
			return sentence.id === row.id && sameRefs(sentence.source_ids, row.source_ids);
		});
		const citations = matches && contract.targets.every((target) => target.sentences.length === rows.length
			&& rows.every((row, index) => target.sentences[index].id === row.id
				&& sameRefs(target.sentences[index].source_ids, row.source_ids) && row.source_ids.every((id) => Object.hasOwn(target.sources, id))));
		const bindings = matches && version.sentences.every((sentence, index) => {
			const row = rows[index];
			const tokens = sentence.text.match(/\{[^{}]*\}/g) ?? [];
			if (!sameRefs(tokens, row.placeholders) || !plainUnboundProse(sentence.text)) return false;
			const literal = sentence.text.replace(/\{[^{}]*\}/g, " ").normalize("NFKC").toLowerCase();
			try { return contract.targets.every((target) => {
				const facts = Object.values(target.bindings).map((name) => name.normalize("NFKC").toLowerCase());
				return facts.every((fact) => !literal.includes(fact)) && Boolean(bindSentence(sentence.text, target.bindings));
			}); } catch { return false; }
		});
		return [receipt("pinned_provenance", provenance, "exact_rule_outcome_targets"),
			receipt("citation_coverage", provenance && citations, "exact_order_and_refs"),
			receipt("placeholder_bindings_v2", provenance && bindings, "host_bound_values_only_not_meaning")];
	}
	let placeholders = provenance && Boolean(contract.draft)
		&& ruleSlotDigest(version.sentences) === ruleSlotDigest(contract.draft);
	for (const target of contract.targets) {
		citations &&= version.sentences.length === target.sentences.length && version.sentences.every((row, i) => {
			const expected = target.sentences[i];
			return row.id === expected.id && row.source_ids.length > 0
				&& ruleSlotDigest(row.source_ids) === ruleSlotDigest(expected.source_ids)
				&& row.source_ids.every((id) => Object.hasOwn(target.sources, id));
		});
		try {
			placeholders &&= version.sentences.length === target.sentences.length && version.sentences.every((row, i) =>
				bindSentence(row.text, target.bindings) === target.sentences[i].text);
		} catch { placeholders = false; }
	}
	return [["pinned_provenance", provenance, "exact_rule_outcome_targets"], ["citation_coverage", citations, "exact_order_and_refs"],
		["placeholder_replay", placeholders, "exact_bound_baseline"],].map(([id, truth, reason]) => ({
		id: id as string, status: truth ? "passed" : "failed", reason: reason as string,
	}));
}
