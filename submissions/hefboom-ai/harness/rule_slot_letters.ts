// SPDX-License-Identifier: Apache-2.0
import { defineExtension, defineTool } from "@earendil-works/pi-durable";
import { obj, str } from "@earendil-works/pi-schema";
import { appendTrailEvent } from "./trail.ts";
import { bindSentence, blockId, ruleSlotDigest, type Citation, type Sentence } from "./rule_slots.ts";
import { resolveSlot, type Cards, type Catalog, type SlotStatus, type Store } from "./rule_slot_store.ts";

export function assembleRuleSlots(catalog: Catalog, store: Store | undefined, cards: Cards, slug: string) {
	const profile = catalog.profiles.find((row) => row.case === slug);
	if (!profile) return null;
	const resolved = profile.keys.map((key) => {
		const contract = catalog.blocks.find((block) => blockId(block) === blockId(key));
		const target = contract?.targets.find((row) => row.case === slug);
		const chosen = contract && target ? resolveSlot(contract, store, cards) : null;
		const manifest = { slot_id: key.slot_id, block_key: blockId(key), status: chosen?.status ?? "unavailable" as SlotStatus,
			version_sha256: chosen?.revision?.version.version_sha256 ?? null, revision_id: chosen?.revision?.id ?? null,
			review_request_id: chosen?.run?.review_request_id ?? null, source_refs: target?.sources ?? {},
			provenance: target ? { fixture_id: target.fixture_id, rule_id: target.rule_id, outcome: target.outcome,
				stage: target.stage, commit: target.commit, case_sha256: target.case_sha256 } : null };
		return { manifest, target, version: chosen?.revision?.version };
	});
	const slots = resolved.map((row) => row.manifest);
	const blockers = slots.filter((slot) => slot.status !== "ready").map(({ slot_id, block_key, status }) => ({ slot_id, block_key, status }));
	const manifest = { kind: "letter_assembly" as const, case: slug, heading: profile.heading, notice: profile.notice, slots, blockers,
		status: blockers.length ? "blocked" as const : "ready" as const };
	if (manifest.status === "blocked") return { manifest, document: null };
	const blocks = resolved.map(({ manifest, target, version }) => ({ ...manifest, sources: target!.sources,
		sentences: version!.sentences.map((sentence): Sentence => ({ ...sentence, text: bindSentence(sentence.text, target!.bindings) })) }));
	const assembly_sha256 = ruleSlotDigest({ manifest, blocks });
	const url = `/api/letters/${slug}/preview`;
	return { manifest: { ...manifest, assembly_sha256, htmlUrl: `${url}.html`, pdfUrl: `${url}.pdf` },
		document: { heading: profile.heading, notice: profile.notice, blocks, assembly_sha256 } };
}

type Assembly = NonNullable<ReturnType<typeof assembleRuleSlots>>;
type Document = NonNullable<Assembly["document"]>;
const escape = (value: string) => value.replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]!);
const targetUrl = (citation: Citation) => citation.url?.startsWith("https://") ? citation.url : undefined;

// Presentation only: the look of a Dutch government letter on an A4 sheet. No sentence, source or order changes here.
const LETTER_CSS = `
@page{size:A4;margin:20mm 20mm 18mm 25mm}
*{box-sizing:border-box}
html{background:#f3f3f3}
body{margin:0;font:15px/1.6 Verdana,"DejaVu Sans",Geneva,sans-serif;color:#1a1a1a}
main{max-width:210mm;min-height:297mm;margin:24px auto;padding:clamp(20px,6vw,22mm) clamp(20px,6vw,22mm) clamp(20px,6vw,20mm) clamp(20px,7vw,25mm);background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.25)}
a{color:#01689b;text-underline-offset:2px}
p,li{overflow-wrap:anywhere;break-inside:avoid}
header{margin:0 0 2em}
.letterhead{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:16px 32px;align-items:start;margin:0 0 3.2em}
.sender{border-left:6px solid #154273;padding:2px 0 2px 12px}
.sender p{margin:0}
.sender .org{font-size:1.2em;font-weight:700;color:#154273;line-height:1.3}
.sender .fictional{font-size:.8em;color:#535353}
.ref{margin:0;font-size:.8em;line-height:1.45;color:#535353}
.ref dt{margin:0;font-weight:700;color:#1a1a1a}
.ref dd{margin:0 0 .7em}
h1{font-size:1.45em;line-height:1.3;margin:0 0 .6em;color:#154273}
h1+p{margin:0}
section[data-slot]{margin:0 0 1.15em}
section[data-slot] p{margin:0 0 .3em}
sup{font-size:.68em;line-height:0;white-space:nowrap}
sup a{text-decoration:none;padding:0 1px}
sup a:hover,sup a:focus{text-decoration:underline}
.sources{margin:2.6em 0 0;padding:1em 0 0;border-top:1px solid #b4b4b4;font-size:.82em;line-height:1.5}
.sources h2{font-size:1em;margin:0 0 .5em;color:#154273}
.sources ol{margin:0;padding-left:1.8em}
.sources li{margin:0 0 .55em}
.sources li:target{background:#e5f1f9}
small{display:block;font-size:1em;color:#535353}
.digital{display:flex;gap:16px;align-items:center;margin:2.2em 0 0;break-inside:avoid}
.digital img{width:28mm;height:28mm;image-rendering:pixelated;flex:none}
.digital p{margin:0}
.digital small{overflow-wrap:anywhere}
.bar{position:sticky;top:0;z-index:1;display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;padding:10px 16px;background:#154273;color:#fff;font-size:14px}
.bar a,.bar button{font:inherit;color:#fff;background:none;border:1px solid rgba(255,255,255,.55);border-radius:4px;padding:6px 12px;min-height:36px;display:inline-flex;align-items:center;text-decoration:none;cursor:pointer}
.bar a:hover,.bar button:hover{background:rgba(255,255,255,.14)}
.bar span{flex:1;min-width:12em}
@media (max-width:600px){.letterhead{grid-template-columns:minmax(0,1fr);margin-bottom:2em}}
@media print{html{background:#fff}body{font-size:9.5pt}main{max-width:none;min-height:0;margin:0;padding:0;box-shadow:none}.bar{display:none}a{color:inherit}}
`;
// Plain names for the pinned source ids that have no label of their own (Klare Taal's copy, as in the workbench).
const SOURCE_LABELS: Record<string, string> = {
	"nathan-minor": "Leeftijd in de test", "nathan-parent-1": "Ouder in de test",
	"nathan-indicator-meaning": "Uitleg over het gezagsgegeven", "nathan-authority-rule": "Toegepaste regel over gezag",
	"nathan-recorded-indicator": "Gezagsgegeven in de test", "nathan-recorded-outcome": "Uitkomst van de gezagscheck in de test",
};

// Where the resident opens this letter on a phone: the address, and the QR code of that address as an image.
export type LetterLink = { url: string; qr: string };

// `page` adds the screen-only bar of the letter's own page; the embedded preview and the pdf have none.
// `link` adds the QR code. The phone page itself is rendered without it.
function renderAssembly(document: Document, page?: { pdfUrl?: string }, link?: LetterLink) {
	const sources = new Map<string, Citation>();
	for (const { sentences, sources: refs } of document.blocks) for (const row of sentences) for (const id of row.source_ids) {
		if (!sources.has(id)) sources.set(id, refs[id]);
	}
	const ids = [...sources.keys()];
	const bar = page ? `<nav class="bar" aria-label="Voorbeeld"><a href="/">← Terug naar de werkbank</a><span>Voorbeeld van de brief. Er wordt niets verstuurd.</span>${page.pdfUrl ? `<a href="${escape(page.pdfUrl)}">Pdf</a>` : ""}<button type="button" onclick="print()">Afdrukken</button></nav>` : "";
	return `<!doctype html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escape(document.heading)}</title><style>${LETTER_CSS}</style></head><body>${bar}<main><header><div class="letterhead"><div class="sender"><p class="org">Voorbeeldgemeente</p><p class="fictional">Fictief voorbeeld — geen echt besluit van een gemeente</p></div><dl class="ref"><dt>Kenmerk</dt><dd title="${document.assembly_sha256}">${document.assembly_sha256.slice(0, 12)}</dd><dt>Status</dt><dd>Voorbeeld, niet verstuurd</dd></dl></div><h1>${escape(document.heading)}</h1>${document.notice ? `<p>${escape(document.notice)}</p>` : ""}</header>${document.blocks.map((block) =>
	`<section data-slot="${escape(block.slot_id)}" data-version="${block.version_sha256}">${block.sentences.map(({ id, text, source_ids }) =>
		`<p id="${escape(id)}">${escape(text)}${source_ids.length ? `&nbsp;<sup>${source_ids.map((key) => `<a href="#source-${escape(key)}" aria-label="Bron ${ids.indexOf(key) + 1}">${ids.indexOf(key) + 1}</a>`).join(", ")}</sup>` : ""}</p>`).join("\n")}</section>`).join("\n")}${link ? `
<aside class="digital"><img src="${escape(link.qr)}" alt="QR-code naar deze brief op uw telefoon"><p>Scan de code met uw telefoon. Dan kunt u deze brief lezen en laten voorlezen.<small>${escape(link.url)}</small></p></aside>` : ""}
<section class="sources"><h2>Bronnen en controle</h2><ol>${ids.map((id) => {
	const citation = sources.get(id)!;
	const url = targetUrl(citation);
	const label = escape(SOURCE_LABELS[citation.label] ?? citation.label);
	return `<li id="source-${escape(id)}">${url ? `<a href="${escape(url)}">${label}</a>` : label}${citation.detail ? `<small>${escape(citation.detail)}</small>` : ""}</li>`;
}).join("")}</ol></section></main></body></html>`;
}

// The letter's own page while the letter is still blocked: no letter text, only where to go.
const NOT_READY_PAGE = `<!doctype html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Brief nog niet klaar</title><style>${LETTER_CSS}main{min-height:0}</style></head><body><nav class="bar" aria-label="Voorbeeld"><a href="/">← Terug naar de werkbank</a><span></span></nav><main><h1>Deze brief is nog niet klaar</h1><p>Nog niet alle tekstvakken zijn getest en door de ambtenaar en de jurist goedgekeurd. In de werkbank ziet u welke tekstvakken nog open staan.</p></main></body></html>`;

export function ruleSlotLetterRoute(read: (caseId: string) => Promise<Assembly | null>, print: (html: string) => Promise<Buffer>, pdfEnabled: boolean,
	link: (caseId: string) => LetterLink | undefined = () => undefined) {
	return async (method: string | undefined, url: string | undefined) => {
		// /brief/<case> is the letter's own page; the /api routes serve the embedded preview, the pdf and the manifest.
		// `digital` hands the approved letter to the phone-page server: the page and the text of each sentence, from one assembly.
		const match = /^\/(?:api\/letters\/([a-z]+)\/(manifest|digital|preview\.html|preview\.pdf)|brief\/([a-z]+))$/.exec(url ?? "");
		if (!match) return undefined;
		const empty = { type: "application/json", payload: '{"error":"preview_not_available"}' };
		if (method !== "GET") return { status: 405, ...empty };
		const slug = match[1] ?? match[3], action = match[2] ?? "page";
		try {
			const result = await read(slug);
			if (!result) return { status: 404, ...empty };
			if (action === "page") {
				const html = { type: "text/html; charset=utf-8" };
				if (!result.document) return { status: 404, ...html, payload: NOT_READY_PAGE };
				return { status: 200, ...html, payload: renderAssembly(result.document, { pdfUrl: manifestFor(result, pdfEnabled).pdfUrl }, link(slug)) };
			}
			if (action === "manifest") return { status: 200, type: "application/json", payload: JSON.stringify(manifestFor(result, pdfEnabled)) };
			if (!result.document || (action === "preview.pdf" && !pdfEnabled)) return { status: 404, ...empty };
			if (action === "digital") return { status: 200, type: "application/json", payload: JSON.stringify({
				assembly_sha256: result.document.assembly_sha256, html: renderAssembly(result.document),
				sentences: Object.fromEntries(result.document.blocks.flatMap((block) => block.sentences.map(({ id, text }) => [id, text]))) }) };
			const html = renderAssembly(result.document, undefined, link(slug));
			if (action === "preview.html") return { status: 200, type: "text/html; charset=utf-8", payload: html };
			const pdf = await print(html);
			if ((await read(slug))?.document?.assembly_sha256 !== result.document.assembly_sha256) return { status: 404, ...empty };
			return { status: 200, type: "application/pdf", payload: pdf };
		} catch { return { status: 503, ...empty }; }
	};
}

export function ruleSlotLetterTools(readCatalog: () => Promise<Catalog>, read: (key: string) => Promise<Assembly | null>, pdfEnabled: boolean) {
	const text = (value: unknown) => [{ type: "text" as const, text: JSON.stringify(value) }];
	const list = defineTool({ name: "list_cases", parameters: obj({}), replay: "safe",
		description: "List fictional cases and required rule-slot blocks.",
		execute: async () => ({ output: text((await readCatalog()).profiles) }) });
	const make = defineTool({ name: "make_letter", parameters: obj({ case: str() }), replay: "safe",
		description: "Assemble only current approved blocks. If blocked, name every required block that is not ready.",
		execute: async (args, api, context) => {
			const assembly = await read(args.case);
			if (!assembly) return { output: text({ error: "unknown_case" }) };
			const manifest = manifestFor(assembly, pdfEnabled);
			await api.commit((tx) => appendTrailEvent(tx, args.case, { id: `assembly:${api.taskId}`, kind: "system",
				action: assembly.document ? "assembly_ready" : "assembly_blocked", recorded_at_ms: api.now(),
				blockers: manifest.blockers, assembly_sha256: assembly.document?.assembly_sha256 ?? null }), context);
			return { output: text(manifest), details: { kind: "letter_assembly", manifest,
				shown: assembly.document ? { case: args.case, letterUrl: manifest.htmlUrl, pdfUrl: manifest.pdfUrl } : undefined } };
		} });
	const inspect = defineTool({ name: "inspect_letter", parameters: obj({ case: str() }), replay: "safe",
		description: "Inspect the current approved assembly and its sources, or the missing/ineligible slots.",
		execute: async (args) => {
			const assembly = await read(args.case);
			return { output: text(assembly ? { manifest: manifestFor(assembly, pdfEnabled), document: assembly.document } : { error: "unknown_case" }) };
		} });
	return defineExtension({ name: "letters", tools: [list, make, inspect] });
}

export function manifestFor(assembly: Assembly, pdfEnabled: boolean) {
	return pdfEnabled ? assembly.manifest : { ...assembly.manifest, pdfUrl: undefined };
}
