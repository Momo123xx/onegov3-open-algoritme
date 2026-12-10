// SPDX-License-Identifier: Apache-2.0
import type { Sentence } from "./rule_slots.ts";

export type AuthoringPolicy = {
	id: string;
	public_clauses: string[];
	rows: { id: string; claim: string; placeholders: string[]; source_ids: string[] }[];
};
export const WORDING = { shorter: "Gebruik minder woorden.", simpler: "Gebruik eenvoudigere woorden.",
	clearer_source: "Maak duidelijker waar het gegeven vandaan komt.", less_formal: "Schrijf minder formeel." } as const;
export type Wording = keyof typeof WORDING;
export const isWording = (value: unknown): value is Wording => typeof value === "string" && Object.hasOwn(WORDING, value);
// The reading levels a person can ask a live draft for. The examples show the level only: their subject is unrelated on purpose.
export const LEVELS = {
	A2: { rule: "korte zinnen, alledaagse woorden en zo min mogelijk vaktermen",
		examples: ["U krijgt de vergunning nog niet, want wij missen een papier van u.", "Dit staat in de lijst van de gemeente."] },
	B1: { rule: "eenvoudige zinnen en bekende woorden; een vakterm mag alleen als hij nodig is",
		examples: ["U krijgt de vergunning nog niet, omdat een document in uw aanvraag ontbreekt.", "Dit gegeven komt uit het register van de gemeente."] },
	B2: { rule: "iets langere zinnen en formelere woorden mogen, zolang de tekst helder blijft",
		examples: ["De vergunning kan nog niet worden verleend, omdat uw aanvraag niet alle vereiste documenten bevat.", "Dit gegeven is overgenomen uit de registratie die de gemeente bijhoudt."] },
} as const;
export type Level = keyof typeof LEVELS;
export const isLevel = (value: unknown): value is Level => typeof value === "string" && Object.hasOwn(LEVELS, value);
export type DraftRequest = { systemPrompt: string; content: string };
export type AuthorDraft = (request: DraftRequest) => Promise<string>;

// Flesch-Douma reading ease for Dutch: a deterministic indication, never a test and not a measurement of a language level.
export function readability(sentences: readonly { text: string }[]) {
	const words = sentences.flatMap(({ text }) => text.replace(/\{[^{}]*\}/g, "naam").match(/\p{L}+/gu) ?? []);
	if (!words.length) return null;
	const syllables = words.reduce((sum, word) => sum + Math.max(1, (word.toLowerCase().replace(/ij/g, "y").match(/[aeiouyáéíóúàèëïöü]+/g) ?? []).length), 0);
	return { formula: "flesch-douma" as const, words_per_sentence: Math.round(words.length / sentences.length),
		score: Math.round(206.84 - 77 * (syllables / words.length) - 0.93 * (words.length / sentences.length)) };
}

// An explicit projection: no case metadata, evidence refs, fixtures or accepted answers.
export function authoringRequest(policy: AuthoringPolicy, wording?: Wording, level?: Level): DraftRequest {
	const levels = level ? ` Taalniveau ${level} betekent: ${LEVELS[level].rule}. Zo klinken twee andere boodschappen per niveau; neem alleen het niveau over, niet de inhoud. ${
		Object.entries(LEVELS).map(([name, { examples }]) => `${name}: ${examples.map((example) => `"${example}"`).join(" ")}`).join(" ")}` : "";
	return {
		systemPrompt: `Schrijf drie korte zinnen ${level ? `op taalniveau ${level}` : "in eenvoudig Nederlands"} voor een voorbeeldbrief. Gebruik alleen de openbare regels en gevraagde beweringen. Voeg geen namen, feiten, beslissingen, acties of advies toe. Beschrijf geen nieuwe raadpleging. Antwoord uitsluitend met een JSON-array van drie tekstwaarden in de gevraagde volgorde, zonder opmaak. Neem eventuele plaatshouders letterlijk over.${levels}`,
		content: JSON.stringify({ openbare_regels: policy.public_clauses, ...(level ? { taalniveau: level } : {}), ...(wording ? { formulering: WORDING[wording] } : {}),
			zinnen: policy.rows.map(({ claim, placeholders }) =>
			({ bewering: claim, plaatshouders: placeholders })) }),
	};
}

export function authoredSentences(raw: string, policy: AuthoringPolicy): Sentence[] | null {
	if (typeof raw !== "string" || raw.length > 1800) return null;
	let rows: unknown;
	try { rows = JSON.parse(raw); } catch { return null; }
	if (!Array.isArray(rows) || rows.length !== policy.rows.length || rows.some((row) => typeof row !== "string"
		|| row.trim() !== row || row.length < 1 || row.length > 240 || /[\r\n]/.test(row))) return null;
	return policy.rows.map(({ id, source_ids }, index) => ({ id, source_ids: [...source_ids], text: rows[index] }));
}
