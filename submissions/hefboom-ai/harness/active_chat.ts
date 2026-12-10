// SPDX-License-Identifier: Apache-2.0
import { defineDoc, type ConversationId, type Harness } from "@earendil-works/pi-durable";
import type { Context } from "@earendil-works/chord/context";
import type { IncomingMessage } from "node:http";

type Chat = Awaited<ReturnType<Harness["root"]>>;
type AgentChange = NonNullable<Parameters<Harness["createConversation"]>[0]["agent"]>;
export const ActiveChat = defineDoc<{ id: ConversationId | null }>({
	kind: "bode.active_chat", version: 1, scope: "session", initial: () => ({ id: null }), checkpointWhen: () => true,
});

export async function openActiveChat(harness: Harness, root: Chat, agent: AgentChange, context: Context) {
	const id = (await harness.snapshot(ActiveChat, context))?.id;
	let current = id ? await harness.conversation(id, context) : root;
	if (!current) throw new Error("active_conversation_unavailable");
	const watchChat = async (chat: Chat) => {
		const watch = await chat.watch(context, { min: 200, max: 400 });
		const watched = { watch, view: watch.value };
		watch.start(async (call) => { if (call.kind === "value") watched.view = call.value; });
		return watched;
	};
	let watched = await watchChat(current);
	let changing = false;
	return {
		state: () => ({ conversation_id: String(current!.id), view: watched.view }),
		async start(expected: string) {
			if (changing || expected !== String(current!.id)) return null;
			changing = true;
			try {
				// Read a fresh structural view rather than a potentially delayed UI watch.
				const check = await current!.watch(context, { min: 1, max: 1 });
				const docs = check.value.docs;
				await check.stop();
				if (docs["pi.live"]?.run || (docs["pi.inbox"]?.items?.length ?? 0)) return null;
				const next = await harness.createConversation({ ownership: { kind: "ownerless" }, agent }, context);
				const nextWatch = await watchChat(next);
				try {
					const activated = await root.commit(async (tx) => {
						const pointer = await tx.doc(ActiveChat);
						if (String(pointer.id ?? root.id) !== expected) return false;
						pointer.id = next.id;
						return true;
					}, context);
					if (!activated) { await nextWatch.watch.stop(); return null; }
				} catch (error) { await nextWatch.watch.stop(); throw error; }
				const previous = watched;
				current = next;
				watched = nextWatch;
				void previous.watch.stop().catch(() => {});
				return String(next.id);
			} finally { changing = false; }
		},
		async submit(expected: unknown, content: string) {
			if (changing || (expected !== String(current!.id) && !(expected === undefined && current!.id === root.id))) return false;
			changing = true;
			try { await current!.submit({ type: "input", content }, context); return true; }
			finally { changing = false; }
		},
	};
}

export function activeChatRoute(chat: Pick<Awaited<ReturnType<typeof openActiveChat>>, "start" | "submit">, authority: string) {
	return async (request: IncomingMessage) => {
		const starting = request.url === "/api/conversations/new";
		if (!starting && request.url !== "/api/message") return undefined;
		const reply = (status: number, payload: object) => ({ status, payload });
		if (request.method !== "POST") return reply(405, { error: "method" });
		if (request.headers.host !== authority || request.headers.origin !== `http://${authority}`) return reply(403, { error: "origin" });
		if (request.headers["content-type"]?.split(";")[0].trim() !== "application/json") return reply(400, { error: "content_type" });
		const max = starting ? 512 : 16_384;
		const chunks: Buffer[] = [];
		let length = 0;
		for await (const chunk of request) {
			const bytes = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
			length += bytes.length;
			if (length > max) return reply(413, { error: "body_size" });
			chunks.push(bytes);
		}
		let input: unknown;
		try { input = JSON.parse(Buffer.concat(chunks).toString("utf8")); }
		catch { return reply(400, { error: "json" }); }
		if (!input || typeof input !== "object" || Array.isArray(input)) return reply(400, { error: "json" });
		const id = "conversation_id" in input ? input.conversation_id : undefined;
		const conflict = { error: "conversation_changed_or_busy" };
		if (starting) {
			if (typeof id !== "string") return reply(400, { error: "conversation_id" });
			const conversation_id = await chat.start(id);
			return conversation_id ? reply(201, { conversation_id }) : reply(409, conflict);
		}
		const content = "content" in input ? input.content : undefined;
		if (typeof content !== "string" || !content.trim() || content.length > 2000) return reply(400, { error: "content" });
		return await chat.submit(id, content.trim()) ? reply(202, {}) : reply(409, conflict);
	};
}
