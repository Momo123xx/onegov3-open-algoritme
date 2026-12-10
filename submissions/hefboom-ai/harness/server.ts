// A self-hosted harness for the civil servant: a durable agent on GreenPT (EU) whose tools are the pipeline's commands.
// The model talks to the civil servant only. It decides no outcome and writes no text a resident reads.
import { execFile } from "node:child_process";
import { createHash, randomUUID, timingSafeEqual } from "node:crypto";
import { mkdir, readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { dirname, isAbsolute, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { BACKGROUND_CONTEXT } from "@earendil-works/chord/context";
import { createModels, createProvider, envApiKeyAuth, type Model } from "@earendil-works/pi-ai";
import { openAICompletionsApi } from "@earendil-works/pi-ai/api/openai-completions.lazy";
import { createRegistry, defineExtension, Harness, section } from "@earendil-works/pi-durable";
import { openNodeSqliteStorage } from "@earendil-works/pi-durable/storage/sqlite/node";
import { registerExtension } from "./register.ts";
import { CaseTrail, trailExtension, trailRoute } from "./trail.ts";
import { Approvals, approvalDecisionHandler, approvalView, approvalsExtension } from "./approvals.ts";
import { checksExtension } from "./checks.ts";
import { printLocalPdf } from "./local_pdf.ts";
import { activeChatRoute, openActiveChat } from "./active_chat.ts";
import { RuleSlots, generateRuleSlot, generateSlotExtension, resetCaseSlots, ruleSlotView, type Catalog } from "./rule_slot_store.ts";
import { pieceGenerationRoute } from "./piece_generation_route.ts";
import { caseResetRoute } from "./case_reset_route.ts";
import { assembleRuleSlots, manifestFor, ruleSlotLetterRoute, ruleSlotLetterTools, type LetterLink } from "./rule_slot_letters.ts";

const here = dirname(fileURLToPath(import.meta.url));
const data = join(here, ".data");
const context = BACKGROUND_CONTEXT;
const run = promisify(execFile);

const PORT = Number(process.env.HARNESS_PORT ?? 8770);
const MODEL_ID = process.env.HARNESS_MODEL ?? "deepseek-v4.1-flash-1017";
const chromium = process.env.BODE_CHROMIUM_BIN;
const pdfEnabled = Boolean(chromium && isAbsolute(chromium));
if (!process.env.GREENPT_API_KEY?.trim()) throw new Error("GREENPT_API_KEY is missing from the environment");

// Published behind a tunnel at BODE_PUBLIC_HOST: a browser password prompt (BODE_PASSWORD) guards every route
// but the approved-letter read the letter server makes, which returns only what its public /brief page shows.
const PASSWORD = process.env.BODE_PASSWORD?.trim();
const PUBLIC_HOST = process.env.BODE_PUBLIC_HOST?.trim();
if (PUBLIC_HOST && !PASSWORD) throw new Error("BODE_PUBLIC_HOST is set but BODE_PASSWORD is not");
const digest = (text: string) => createHash("sha256").update(text).digest();
const authorised = (header: string | undefined) => {
	if (!PASSWORD) return true;
	const [scheme, encoded] = (header ?? "").split(" ");
	if (scheme !== "Basic" || !encoded) return false;
	const pair = Buffer.from(encoded, "base64").toString("utf8");
	return timingSafeEqual(digest(pair.slice(pair.indexOf(":") + 1)), digest(PASSWORD));
};
const openRead = (method: string | undefined, url: string | undefined) =>
	method === "GET" && /^\/api\/letters\/[a-z]+\/digital$/.test(url ?? "");

const pipeline = async (...args: string[]) =>
	JSON.parse((await run("python3", ["-B", join(here, "pipeline.py"), ...args], { cwd: here })).stdout);

// --- model: one provider, one pinned snapshot, EU endpoint ---
const model: Model<"openai-completions"> = {
	id: MODEL_ID, name: "DeepSeek V4.1 Flash (GreenPT, EU)", api: "openai-completions", provider: "greenpt",
	baseUrl: "https://api.greenpt.ai/v1", reasoning: false, input: ["text"],
	cost: { input: 0.36, output: 1.45, cacheRead: 0.04, cacheWrite: 0 }, contextWindow: 1_000_000, maxTokens: 4000,
	compat: { supportsDeveloperRole: false, supportsReasoningEffort: false },
};
const models = createModels();
models.setProvider(createProvider({
	id: "greenpt", name: "GreenPT", baseUrl: model.baseUrl,
	auth: { apiKey: envApiKeyAuth("GreenPT API key", ["GREENPT_API_KEY"]) }, models: [model], api: openAICompletionsApi(),
}));

// The active harness never mounts legacy previews or reads legacy generated artifacts.
// The committed legacy package remains independently available as an explicit fallback.
const readCatalog = (): Promise<Catalog> => pipeline("rule_slot_input");
const knownCases = new Set((await readCatalog()).profiles.map((row) => row.case));
const readAssembly = async (key: string) => {
	if (!knownCases.has(key)) return null;
	const catalog = await readCatalog();
	const approvals = await readApprovals();
	return assembleRuleSlots(catalog, await readSlots(), approvals.requests, key);
};
// The phone page lives on the letter server. Without its address, or with one that is not a private LAN address, letters carry no QR code.
const letterBase = process.env.BODE_LETTER_BASE_URL?.trim();
const letterLinks = new Map<string, LetterLink>();
if (letterBase) try {
	for (const key of knownCases) letterLinks.set(key, await pipeline("letter_link", key, letterBase));
} catch { letterLinks.clear(); console.log(`letter link off: ${letterBase} is not a usable address`); }
const registry = createRegistry();
registry.install(ruleSlotLetterTools(readCatalog, readAssembly, pdfEnabled));
registry.install(defineExtension({
	name: "workbench_role",
	sections: [section("role", () => [
		"You assist a civil servant who prepares letters that explain an algorithm's outcome to a resident.",
		"Rules you never break:",
		"- You decide no outcome and state no fact about a case yourself. Call a tool and report what it returned.",
		"- You may draft a piece only inside the civil servant's workbench, never for direct delivery to a resident.",
		"- A draft must pass the required tests and both the ambtenaar and jurist must approve that exact revision before it can reach a resident. You cannot record either role's decision. The renderer reads only approved text; never bypass it.",
		"- All assembled letters use the current approved version of every required rule slot; name all blockers. Do not use old templates or earlier previews as a substitute.",
		"- On an explicit request, use generate_piece to draft and test a missing or retryable block in one operation. Live drafting receives only public clauses and generic claim instructions. A rejected live draft can be revised only with the person's chosen wording feedback. Never fill blocked text yourself, supply stock text for a failed live draft, or retry without a new request.",
		"- De automatische tests controleren de vereisten voor het tekstvak, niet of de tekst hetzelfde zegt als de bronnen. De ambtenaar en jurist controleren de betekenis en beslissen ieder over precies de geteste versie. Jij legt geen besluit vast. Gebruik de tekst pas in de brief na beide goedkeuringen.",
		"- A reviewer can report an algorithm error on one source of a block (status algorithm_error). That block stays out of every letter and new wording cannot fix it; say which source was reported and never redraft it.",
		"- Nathan has no municipal decision, in either of his two cases: nathan and nathansamen are separate fictional test situations.",
		"- When the pipeline refuses a case, say so and say what is missing. Do not fill the gap.",
		"- All cases are fictional test cases.",
		"How you answer:",
		"- Start with the result in one sentence. Then at most three sentences of support.",
		"- The letter shows beside the conversation. Do not repeat it unless asked.",
		"- Write for a civil servant, not a developer. Never name a tool, a field or a code; say in plain words what you did.",
		"- For the rule and the decision, quote the letter's own sentences when there is a letter. Give the source when asked why.",
		"- Use a short list only for several parallel items. No headings, no tables.",
		"- Answer in the language the civil servant writes in.",
	].join("\n"), { tag: false })],
}));

registry.install(registerExtension(pipeline));
const readTrailInput = (caseId: string) => pipeline("rule_slot_trail", caseId);
registry.install(trailExtension(readTrailInput));
registry.install(approvalsExtension());
registry.install(checksExtension(() => pipeline("check_meaning")));
const generate = generateRuleSlot(readCatalog, async ({ systemPrompt, content }) => {
	// A fresh completion: no workbench transcript, case/fixture data, tools, or validator fixtures.
	const result = await models.complete(model, { systemPrompt, messages: [{ role: "user", content, timestamp: Date.now() }] },
		{ maxTokens: 16_000, maxRetries: 0, signal: AbortSignal.timeout(60_000) });
	if (result.stopReason !== "stop" || !result.content.some((part) => part.type === "text")
		|| result.content.some((part) => part.type === "toolCall")) throw new Error("draft_completion_unavailable");
	return result.content.filter((part) => part.type === "text").map(({ text }) => text).join("");
});
registry.install(generateSlotExtension(generate));

// --- durable state: one SQLite file; a restart continues the same conversation ---
await mkdir(data, { recursive: true });
const harness = await Harness.open(await openNodeSqliteStorage(join(data, "rule-slots.sqlite")), { models, registry }, context);
const agent = { model: { provider: "greenpt", modelId: MODEL_ID } };
const root = await harness.root(context, { agent });
const chat = await openActiveChat(harness, root, agent, context);

const handleTrail = trailRoute((key) => knownCases.has(key), readTrailInput,
	async (key) => (await harness.snapshot(CaseTrail, key, context))?.events);
const handleApprovalDecision = approvalDecisionHandler(`http://127.0.0.1:${PORT}`,
	(change) => root.commit(change, context));
const readSlots = () => harness.snapshot(RuleSlots, context);
const readApprovals = async () => approvalView(await harness.snapshot(Approvals, context));
const handleAssembly = ruleSlotLetterRoute(readAssembly, (html) => printLocalPdf(html, chromium), pdfEnabled, (key) => letterLinks.get(key));
const state = async () => {
	const catalog = await readCatalog();
	const approvals = await readApprovals();
	const slots = await readSlots();
	const assemblies = catalog.profiles.map(({ case: key }) => manifestFor(assembleRuleSlots(catalog, slots, approvals.requests, key)!, pdfEnabled));
	const cases = assemblies.map((item) => ({ case: item.case, heading: item.heading, made: item.status === "ready",
		letterUrl: item.htmlUrl, pdfUrl: item.pdfUrl }));
	const { conversation_id, view } = chat.state();
	return { model: MODEL_ID, conversation_id, cases, entries: view.entries, live: view.docs["pi.live"], inbox: view.docs["pi.inbox"], usage: view.docs["pi.usage"],
		approvals, pieces: ruleSlotView(catalog, slots, approvals.requests), assemblies };
};
const handleChat = activeChatRoute(chat, `127.0.0.1:${PORT}`);
const handleGeneration = pieceGenerationRoute(`127.0.0.1:${PORT}`, generate, () => ({
	read: async () => ({ store: await readSlots(), cards: (await readApprovals()).requests }),
	commit: (change) => root.commit(change, context), id: randomUUID(), now: Date.now,
}));
const handleReset = caseResetRoute(`127.0.0.1:${PORT}`, resetCaseSlots(readCatalog),
	() => ({ commit: (change) => root.commit(change, context), id: randomUUID(), now: Date.now }));

const server = createServer(async (request, response) => {
	const send = (status: number, type: string, payload: string | Buffer) => { response.writeHead(status, { "Content-Type": type, "Cache-Control": "no-store" }); response.end(payload); };
	if (!openRead(request.method, request.url) && !authorised(request.headers.authorization)) {
		response.writeHead(401, { "WWW-Authenticate": 'Basic realm="Hefboom-Bode", charset="UTF-8"', "Content-Type": "text/plain; charset=utf-8" });
		return response.end("Wachtwoord nodig.\n");
	}
	// Through the tunnel the page's own origin is the public one; the origin-checked routes know only the local one.
	if (PUBLIC_HOST && request.headers.host === PUBLIC_HOST) {
		request.headers.host = `127.0.0.1:${PORT}`;
		if (request.headers.origin === `https://${PUBLIC_HOST}`) request.headers.origin = `http://127.0.0.1:${PORT}`;
	}
	try {
		if (request.method === "GET" && request.url === "/") return send(200, "text/html; charset=utf-8", await readFile(join(here, "index.html")));
		if (request.method === "GET" && request.url === "/api/state") return send(200, "application/json", JSON.stringify(await state()));
		const assembly = await handleAssembly(request.method, request.url);
		if (assembly) return send(assembly.status, assembly.type, assembly.payload);
		const trace = await handleTrail(request.method, request.url);
		if (trace) return send(trace.status, "application/json", JSON.stringify(trace.body));
		const decision = await handleApprovalDecision(request);
		if (decision) return send(decision.status, "application/json", JSON.stringify(decision.payload));
		const generation = await handleGeneration(request);
		if (generation) return send(generation.status, "application/json", JSON.stringify(generation.payload));
		const reset = await handleReset(request);
		if (reset) return send(reset.status, "application/json", JSON.stringify(reset.payload));
		const chatReply = await handleChat(request);
		if (chatReply) return send(chatReply.status, "application/json", JSON.stringify(chatReply.payload));
		send(404, "text/plain", "not found");
	} catch (error) {
		send(500, "application/json", JSON.stringify({ error: String(error) }));
	}
});
server.listen(PORT, "127.0.0.1", () => console.log(`harness  http://127.0.0.1:${PORT}\nmodel    ${MODEL_ID} via GreenPT (EU)`));

const stop = async () => { server.close(); await harness.close(context); process.exit(0); };
process.on("SIGINT", stop);
process.on("SIGTERM", stop);
