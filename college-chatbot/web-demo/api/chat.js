// Vercel serverless function: answers chatbot questions with Claude.
// The Anthropic API key stays here on the server (Vercel env var ANTHROPIC_API_KEY);
// the page only sends the question plus the passages and class context it already shows.
//
//   GET  /api/chat  -> { ai: true|false }      (is a key configured?)
//   POST /api/chat  -> { text } | { text: null, refused: true } | { error }
import Anthropic from "@anthropic-ai/sdk";
import { SYSTEM_PROMPT } from "./prompt.js";

const MODEL = process.env.CHATBOT_MODEL || "claude-opus-5-5";
const client = process.env.ANTHROPIC_API_KEY ? new Anthropic({ maxRetries: 1, timeout: 45_000 }) : null;

// Simple per-instance limit so a public page can't run up a large bill.
// (Each serverless instance keeps its own counts; it's a brake, not a guarantee.)
const LIMIT = Number(process.env.CHATBOT_RATE_LIMIT || 20);   // questions per visitor
const WINDOW_MS = 10 * 60 * 1000;                             // per 10 minutes
const seen = new Map();
function overLimit(ip) {
  const now = Date.now();
  const list = (seen.get(ip) || []).filter((t) => now - t < WINDOW_MS);
  list.push(now);
  seen.set(ip, list);
  if (seen.size > 5000) seen.clear();
  return list.length > LIMIT;
}

const clip = (s, n) => String(s ?? "").slice(0, n);

// Keep only alternating user/assistant turns that start with the user.
function cleanHistory(raw) {
  const out = [];
  for (const m of Array.isArray(raw) ? raw.slice(-8) : []) {
    if (!m || typeof m.content !== "string" || !["user", "assistant"].includes(m.role)) continue;
    const want = out.length % 2 === 0 ? "user" : "assistant";
    if (m.role !== want) continue;
    out.push({ role: m.role, content: clip(m.content, 1500) });
  }
  if (out.length % 2 === 1) out.pop(); // must end on an assistant turn before the new question
  return out;
}

export default async function handler(req, res) {
  if (req.method === "GET") return res.status(200).json({ ai: Boolean(client) });
  if (req.method !== "POST") return res.status(405).json({ error: "Method not allowed" });
  if (!client) return res.status(503).json({ error: "AI answers are not configured on this site." });

  // Only accept calls from this site's own pages.
  const origin = req.headers.origin;
  if (origin) {
    try {
      if (new URL(origin).host !== req.headers.host) return res.status(403).json({ error: "Forbidden" });
    } catch {
      return res.status(403).json({ error: "Forbidden" });
    }
  }

  const ip = String(req.headers["x-forwarded-for"] || "").split(",")[0].trim() || "unknown";
  if (overLimit(ip)) return res.status(429).json({ error: "Too many questions. Please try again in a few minutes." });

  const body = typeof req.body === "string" ? safeJson(req.body) : req.body || {};
  const question = clip(body.question, 1000).trim();
  if (!question) return res.status(400).json({ error: "Please type a question." });
  const knowledge = clip(body.knowledge, 9000) || "(no relevant passages)";
  const context = clip(body.context, 3000) || "No class selected.";

  const messages = [
    ...cleanHistory(body.history),
    { role: "user", content: `KNOWLEDGE:\n${knowledge}\n\nCLASS:\n${context}\n\nQuestion: ${question}` },
  ];

  try {
    const response = await client.beta.messages.create({
      model: MODEL,
      max_tokens: 4000,
      system: [{ type: "text", text: SYSTEM_PROMPT, cache_control: { type: "ephemeral" } }],
      output_config: { effort: "low" },           // quick, low-cost chat answers
      betas: ["server-side-fallback-2026-07-01"],
      fallbacks: "default",                         // if a safety classifier declines, retry on a fallback model
      messages,
    });
    if (response.stop_reason === "refusal") return res.status(200).json({ text: null, refused: true });
    const text = response.content
      .filter((b) => b.type === "text")
      .map((b) => b.text)
      .join("")
      .trim();
    return res.status(200).json({ text: text || null });
  } catch (error) {
    if (error instanceof Anthropic.AuthenticationError) {
      console.error("Anthropic API key rejected");
      return res.status(503).json({ error: "AI answers are not available right now." });
    }
    if (error instanceof Anthropic.RateLimitError) {
      return res.status(429).json({ error: "The AI is busy. Please try again shortly." });
    }
    if (error instanceof Anthropic.APIError) {
      console.error("Anthropic API error", error.status, error.message);
      return res.status(502).json({ error: "The AI could not answer right now." });
    }
    console.error("Unexpected error", error);
    return res.status(500).json({ error: "Something went wrong." });
  }
}

function safeJson(s) {
  try {
    return JSON.parse(s);
  } catch {
    return {};
  }
}
