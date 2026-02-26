"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { Input } from "@/components/ui/input";
import { Inputp } from "@/components/ui/apikeyinput";
import { Label } from "@/components/ui/label";
import { ColourfulText } from "@/components/ui/colourful-text";
import { BackgroundBeamsWithCollision } from "@/components/ui/background-beams-with-collision";
import { Credits } from "@/components/Credits";
import { ChevronDown, Mic, MicOff, Volume2, VolumeX } from "lucide-react";
import { AnimatePresence, motion } from "framer-motion";
import ReactMarkdown from "react-markdown";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";

type Role = "user" | "assistant";

type ChatMessage = {
  id: string;
  role: Role;
  content: string;
  structured?: any;
};

type BookOption = {
  title: string;
  job_id: string;
  status?: string;
  progress?: number | null;
  error?: string | null;
  has_chunks?: boolean;
};

function AgentPage() {
  const [jobId, setJobId] = useState("");
  const [bookTitle, setBookTitle] = useState("");
  const [questionHeader, setQuestionHeader] = useState("");
  const [questionDescription, setQuestionDescription] = useState("");
  const [targetAudience, setTargetAudience] = useState("");
  const [chapterTopic, setChapterTopic] = useState("");
  const [provider, setProvider] = useState<"openai" | "gemini">("openai");
  const [language, setLanguage] = useState("en");
  const [difficulty, setDifficulty] = useState("medium");
  const [bloomLevel, setBloomLevel] = useState("apply");
  const [questionTypes, setQuestionTypes] = useState<string[]>(["mcq"]);
  const [questionCount, setQuestionCount] = useState(10);
  const [apiKey, setApiKey] = useState("");
  const [modelName, setModelName] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState("");
  const [showScrollButton, setShowScrollButton] = useState(false);
  const [showWelcome, setShowWelcome] = useState(true);
  const [books, setBooks] = useState<BookOption[]>([]);
  const [booksError, setBooksError] = useState("");
  const [booksLoading, setBooksLoading] = useState(false);
  const [speechEnabled, setSpeechEnabled] = useState(false);
  const [speechSupported, setSpeechSupported] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [technicalMode, setTechnicalMode] = useState(false);
  const [conversationId, setConversationId] = useState("");
  const streamControllerRef = useRef<AbortController | null>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const recognitionRef = useRef<any>(null);
  const markdownProps = useMemo(
    () => ({
      remarkPlugins: [remarkMath],
      rehypePlugins: [rehypeKatex],
    }),
    []
  );
  const inlineMarkdownComponents = useMemo(
    () => ({
      p: ({ children }: { children?: React.ReactNode }) => <span>{children}</span>,
    }),
    []
  );

  const rawApiBase =
    process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000";
  const apiBase = rawApiBase.replace(/\/v1\/?$/, "").replace(/\/$/, "");
  const apiFallbackBase = apiBase.includes("localhost")
    ? apiBase.replace("localhost", "127.0.0.1")
    : apiBase.includes("127.0.0.1")
      ? apiBase.replace("127.0.0.1", "localhost")
      : "";
  const getApiCandidates = (preferred?: string) => {
    const candidates = [preferred || apiBase];
    if (apiFallbackBase && apiFallbackBase !== candidates[0]) {
      candidates.push(apiFallbackBase);
    }
    return Array.from(new Set(candidates));
  };
  const apiBaseRef = useRef<string>(apiBase);

  const logPrefix = "[QuestGen UI]";
  const log = (...args: unknown[]) => console.info(logPrefix, ...args);
  const logWarn = (...args: unknown[]) => console.warn(logPrefix, ...args);
  const logError = (...args: unknown[]) => console.error(logPrefix, ...args);

  const questionTypeOptions = useMemo(
    () => [
      { value: "mcq", label: "MCQ" },
      { value: "true_false", label: "True/False" },
      { value: "short_answer", label: "Short Answer" },
      { value: "long_answer", label: "Long Answer" },
      { value: "case_based", label: "Case Based" },
      { value: "analytical", label: "Analytical" },
    ],
    []
  );

  const selectClassName =
    "w-full h-10 mt-2 bg-neutral-950/70 border border-white/10 text-neutral-100 rounded-lg px-3 focus:outline-none focus:ring-2 focus:ring-blue-500/40 focus:border-blue-400/40";
  const checkboxClassName =
    "h-4 w-4 rounded border border-white/20 bg-neutral-950/70 text-blue-500 focus:ring-2 focus:ring-blue-500/50 accent-blue-500";

  useEffect(() => {
    log("agent page loaded", { apiBase });
  }, [apiBase]);

  useEffect(() => {
    if (messages.length > 0) {
      setShowWelcome(false);
    }
  }, [messages.length]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const SpeechRecognition =
      (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (SpeechRecognition) {
      const recognition = new SpeechRecognition();
      recognition.continuous = false;
      recognition.interimResults = false;
      recognition.onresult = (event: any) => {
        const transcript = event.results[0]?.[0]?.transcript || "";
        if (transcript) {
          setInput((prev) => (prev ? `${prev} ${transcript}` : transcript));
        }
      };
      recognition.onstart = () => setIsListening(true);
      recognition.onend = () => setIsListening(false);
      recognition.onerror = (event: any) => {
        logError("speech recognition error", event);
        setIsListening(false);
      };
      recognitionRef.current = recognition;
      setSpeechSupported(true);
    }
    if ("speechSynthesis" in window) {
      setSpeechSupported(true);
    }
  }, []);

  useEffect(() => {
    if (recognitionRef.current) {
      recognitionRef.current.lang = language === "hi" ? "hi-IN" : "en-US";
    }
  }, [language]);

  useEffect(() => {
    const savedJobId = localStorage.getItem("questgen_job_id");
    if (savedJobId) setJobId(savedJobId);
    const savedBookTitle = localStorage.getItem("questgen_book_title");
    if (savedBookTitle) setBookTitle(savedBookTitle);
    const savedConversationId = localStorage.getItem("questgen_conversation_id");
    if (savedConversationId) {
      setConversationId(savedConversationId);
    } else {
      const nextId = `conv-${Date.now()}`;
      localStorage.setItem("questgen_conversation_id", nextId);
      setConversationId(nextId);
    }
  }, []);

  useEffect(() => {
    const loadBooks = async () => {
      setBooksLoading(true);
      setBooksError("");
      const candidates = getApiCandidates(apiBaseRef.current);
      let lastError: unknown = null;
      let lastUrl = "";
      for (const base of candidates) {
        const url = `${base}/v1/books`;
        lastUrl = url;
        log("books fetch start", { url });
        try {
          const response = await fetch(url);
          log("books fetch response", {
            url,
            status: response.status,
            ok: response.ok,
          });
          if (!response.ok) {
            let errorBody = "";
            try {
              errorBody = await response.text();
            } catch (readError) {
              logError("[books] Failed to read error body", readError);
            }
            logError("[books] Request failed", {
              url,
              status: response.status,
              statusText: response.statusText,
              body: errorBody,
            });
            lastError = new Error(
              `Failed to load books: ${response.status} ${response.statusText}${
                errorBody ? ` - ${errorBody}` : ""
              }`
            );
            break;
          }
          const data = await response.json();
          setBooks((data.books || []) as BookOption[]);
          apiBaseRef.current = base;
          log("[books] Loaded books", {
            url,
            count: (data.books || []).length,
          });
          setBooksLoading(false);
          return;
        } catch (err: unknown) {
          lastError = err;
          logError("[books] Fetch error", err);
        }
      }
      const fallbackMessage =
        lastError instanceof Error
          ? lastError.message
          : "Failed to load books";
      setBooksError(
        lastUrl
          ? `Backend not reachable at ${lastUrl}. ${fallbackMessage}`
          : fallbackMessage
      );
      setBooksLoading(false);
    };
    loadBooks();
  }, [apiBase]);

  useEffect(() => {
    if (books.length === 0) return;
    const isReady = (book?: BookOption) =>
      Boolean(book?.has_chunks) &&
      (!book?.status || book.status === "completed");
    const savedJob = jobId.trim();
    const savedBook = savedJob
      ? books.find((book) => book.job_id === savedJob)
      : undefined;
    const readyBook =
      books.find((book) => isReady(book)) ||
      books.find((book) => Boolean(book.has_chunks));
    const nextBook = savedBook && isReady(savedBook) ? savedBook : readyBook;
    if (!nextBook) {
      logWarn("no indexed books available");
      setJobId("");
      setBookTitle("");
      setBooksError("No indexed book available. Ingest a PDF and wait for indexing.");
      return;
    }
    if (nextBook.job_id !== jobId || nextBook.title !== bookTitle) {
      log("auto-selected book", {
        title: nextBook.title,
        jobId: nextBook.job_id,
      });
      setJobId(nextBook.job_id);
      setBookTitle(nextBook.title);
      localStorage.setItem("questgen_job_id", nextBook.job_id);
      localStorage.setItem("questgen_book_title", nextBook.title);
    }
  }, [books]);

  const cleanupStream = () => {
    if (streamControllerRef.current) {
      streamControllerRef.current.abort();
      streamControllerRef.current = null;
    }
  };

  useEffect(() => {
    return () => cleanupStream();
  }, []);

  const scrollToBottom = () => {
    if (contentRef.current) {
      contentRef.current.scrollTo({
        top: contentRef.current.scrollHeight,
        behavior: "smooth",
      });
    }
  };

  const handleContentScroll = () => {
    if (!contentRef.current) return;
    const { scrollHeight, clientHeight } = contentRef.current;
    setShowScrollButton(scrollHeight > clientHeight + 20);
  };

  useEffect(() => {
    if (contentRef.current) {
      contentRef.current.addEventListener("scroll", handleContentScroll);
      handleContentScroll();
    }
    return () => {
      if (contentRef.current) {
        contentRef.current.removeEventListener("scroll", handleContentScroll);
      }
    };
  }, []);

  const startAgentStream = async (userMessage: string) => {
    const resolvedJobId = jobId.trim() || books[0]?.job_id || "";
    if (!resolvedJobId) {
      logWarn("startAgentStream blocked: no indexed book");
      setError("No indexed book available. Ingest a PDF first.");
      return;
    }
    const selectedBook = books.find((book) => book.job_id === resolvedJobId);
    if (
      selectedBook &&
      (!selectedBook.has_chunks ||
        (selectedBook.status && selectedBook.status !== "completed"))
    ) {
      setError(
        `"${selectedBook.title}" is still indexing. Please wait for completion.`
      );
      return;
    }
    if (resolvedJobId !== jobId) {
      const matched = books.find((book) => book.job_id === resolvedJobId);
      const nextTitle = matched?.title || bookTitle;
      setJobId(resolvedJobId);
      setBookTitle(nextTitle);
      localStorage.setItem("questgen_job_id", resolvedJobId);
      localStorage.setItem("questgen_book_title", nextTitle);
    }
    log("startAgentStream", {
      resolvedJobId,
      provider,
      language,
      difficulty,
      bloomLevel,
      questionTypes,
      questionCount,
      technicalMode,
      hasBookTitle: Boolean(bookTitle),
    });
    setError("");
    cleanupStream();
    setIsStreaming(true);

    const messageId = `${Date.now()}-assistant`;
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-user`, role: "user", content: userMessage },
      { id: messageId, role: "assistant", content: "Generating response..." },
    ]);

    const controller = new AbortController();
    streamControllerRef.current = controller;

    const payload = {
      job_id: resolvedJobId,
      book_title: bookTitle || undefined,
      question_header: questionHeader,
      question_description: questionDescription,
      target_audience: targetAudience || undefined,
      chapter_or_topic: chapterTopic || questionDescription || undefined,
      user_message: userMessage,
      provider,
      model: modelName || undefined,
      language,
      difficulty,
      bloom_level: bloomLevel,
      question_types: questionTypes,
      question_count: questionCount,
      technical_mode: technicalMode,
      api_key: apiKey || undefined,
      conversation_id: conversationId || undefined,
      conversation_state: {
        messages: messages.map((msg) => ({
          role: msg.role,
          content: msg.content,
        })),
        last_output: messages
          .filter((msg) => msg.role === "assistant" && msg.structured)
          .slice(-1)[0]?.structured,
      },
    };

    try {
      const candidates = getApiCandidates(apiBaseRef.current);
      let response: Response | null = null;
      let responseBase = apiBaseRef.current;
      let lastError: unknown = null;
      for (const base of candidates) {
        responseBase = base;
        try {
          response = await fetch(`${base}/v1/agent/stream`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
            signal: controller.signal,
          });
          if (response.ok) {
            apiBaseRef.current = base;
          }
          break;
        } catch (err: unknown) {
          lastError = err;
          logError("stream fetch failed", { base, err });
        }
      }
      if (!response) {
        throw lastError instanceof Error
          ? lastError
          : new Error("Failed to reach backend");
      }

      if (!response.ok) {
        logError("stream response not ok", {
          status: response.status,
          statusText: response.statusText,
          apiBase: responseBase,
        });
        const errorData = await response.json();
        throw new Error(errorData.detail || "Failed to start generation");
      }

      const reader = response.body?.getReader();
      if (!reader) {
        throw new Error("No response stream available");
      }

      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split("\n\n");
        buffer = parts.pop() || "";
        for (const part of parts) {
          const line = part.trim();
          if (!line.startsWith("data:")) continue;
          const jsonPart = line.replace("data:", "").trim();
          try {
            const event = JSON.parse(jsonPart);
            if (event.type === "token") {
              requestAnimationFrame(scrollToBottom);
            }
            if (event.type === "final") {
              const formatted = formatStructuredForChat(event.content);
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === messageId
                    ? {
                        ...msg,
                        content: formatted || msg.content,
                        structured: event.content,
                      }
                    : msg
                )
              );
              if (speechEnabled && formatted) {
                speak(formatted);
              }
              setIsStreaming(false);
            }
            if (event.type === "error") {
              logError("stream event error", event);
              setError(event.content || "Server error");
              setIsStreaming(false);
            }
          } catch (e) {
            logError("Failed to parse stream event:", e);
          }
        }
      }
    } catch (err: unknown) {
      logError("stream failed", err);
      setError(err instanceof Error ? err.message : "Stream failed");
    } finally {
      setIsStreaming(false);
      cleanupStream();
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim()) return;
    if (questionTypes.length === 0) {
      setError("Please select at least one question type.");
      return;
    }
    await startAgentStream(input.trim());
    setInput("");
  };

  const formatStructuredForChat = (structured: any) => {
    if (!structured) return "";
    if (structured.summary) {
      return structured.summary;
    }
    if (structured.questions && structured.questions.length) {
      return `Generated ${structured.questions.length} questions.`;
    }
    return "Response generated.";
  };

  const speak = (text: string) => {
    if (typeof window === "undefined") return;
    if (!("speechSynthesis" in window)) return;
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = language === "hi" ? "hi-IN" : "en-US";
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
  };

  const toggleListening = () => {
    if (!recognitionRef.current) return;
    if (isListening) {
      recognitionRef.current.stop();
      return;
    }
    try {
      recognitionRef.current.start();
    } catch (err) {
      logError("speech recognition start failed", err);
    }
  };

  const truncateText = (value: string, max = 240) => {
    if (!value) return "";
    return value.length > max ? `${value.slice(0, max)}…` : value;
  };

  const renderStructured = (structured: any) => {
    if (!structured) return null;
    const questions = structured.questions || [];
    const authors = structured.authors || [];
    return (
      <div className="mt-2 space-y-6 text-sm">
        {(authors.length > 0 || structured.demo_presented_by) && (
          <div className="text-xs text-slate-400 space-y-1">
            {authors.length > 0 && <p>Authors: {authors.join(", ")}</p>}
            {structured.demo_presented_by && (
              <p>Demo presented by: {structured.demo_presented_by}</p>
            )}
          </div>
        )}
        {structured.summary && (
          <div className="glass-panel rounded-2xl p-4 text-slate-200 leading-relaxed shadow-sm">
            <div className="prose prose-invert max-w-none text-sm">
              <ReactMarkdown {...markdownProps}>
                {structured.summary}
              </ReactMarkdown>
            </div>
          </div>
        )}
        {questions.map((question: any, index: number) => {
          const citations = (question.citations || []).map((cite: any) => ({
            title: cite.book_title || cite.source || cite.book || "Book",
            page: cite.page_number || cite.page || cite.page_num || null,
            section: cite.section_heading || cite.section || null,
            paragraph: cite.paragraph_reference || cite.paragraph || null,
            chunkId: cite.chunk_id || cite.chunkId || null,
            excerpt: cite.excerpt_used || cite.quote || cite.text || "",
          }));
          return (
            <div
              key={question.id || index}
              className="bg-black/40 border border-white/5 rounded-2xl p-5 hover:border-blue-400/30 transition-all"
            >
              <div className="flex justify-between items-start mb-4">
                <span className="px-3 py-1 rounded-full bg-white/10 text-blue-100 text-xs font-semibold uppercase tracking-wide">
                  {question.type || "Question"}
                </span>
                <span className="text-[11px] text-slate-500">
                  Bloom: {question.bloom || "N/A"}
                </span>
              </div>
              <div className="text-slate-100 font-medium mb-4 space-y-2">
                <div className="text-xs uppercase tracking-wide text-slate-400">
                  Question {index + 1}
                </div>
                <div className="prose prose-invert max-w-none text-sm">
                  <ReactMarkdown {...markdownProps}>
                    {question.question}
                  </ReactMarkdown>
                </div>
              </div>
              {question.options?.length > 0 && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2 mb-4">
                  {question.options.map((option: string, idx: number) => (
                    <div
                      key={idx}
                      className="p-3 rounded-lg bg-slate-800/50 border border-slate-700 text-xs text-slate-300"
                    >
                      <ReactMarkdown
                        {...markdownProps}
                        components={inlineMarkdownComponents}
                      >
                        {option}
                      </ReactMarkdown>
                    </div>
                  ))}
                </div>
              )}
              {question.answer && (
                <p className="text-xs text-emerald-300 font-semibold mb-2">
                  Answer:{" "}
                  <span className="text-emerald-200 font-medium">
                    <ReactMarkdown
                      {...markdownProps}
                      components={inlineMarkdownComponents}
                    >
                      {question.answer}
                    </ReactMarkdown>
                  </span>
                </p>
              )}
              {question.explanation && (
                <details className="text-xs text-slate-300">
                  <summary className="cursor-pointer">View explanation</summary>
                  <div className="mt-2 prose prose-invert max-w-none text-xs">
                    <ReactMarkdown {...markdownProps}>
                      {question.explanation}
                    </ReactMarkdown>
                  </div>
                </details>
              )}
              {citations.length > 0 ? (
                <div className="mt-4 rounded-xl border border-white/10 bg-neutral-950/60 p-4">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] uppercase tracking-wide text-slate-400">
                      Citations
                    </span>
                    <span className="text-[11px] text-slate-500">
                      {citations.length} source{citations.length > 1 ? "s" : ""}
                    </span>
                  </div>
                  <div className="mt-3 space-y-3">
                    {citations.map((cite: any, citeIndex: number) => (
                      <div
                        key={`${question.id || index}-cite-${citeIndex}`}
                        className="rounded-lg border border-white/10 bg-neutral-900/60 p-3 text-xs text-slate-300"
                      >
                        <div className="flex flex-wrap gap-2 text-[11px] text-slate-400">
                          <span className="font-semibold text-slate-200">
                            {cite.title}
                          </span>
                          {cite.page && <span>Page {cite.page}</span>}
                          {cite.section && <span>Section: {cite.section}</span>}
                          {cite.paragraph && (
                            <span>Paragraph: {cite.paragraph}</span>
                          )}
                          {cite.chunkId && <span>Chunk {cite.chunkId}</span>}
                        </div>
                        {cite.excerpt && (
                          <p className="mt-2 text-slate-200">
                            “{truncateText(cite.excerpt)}”
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <p className="mt-4 text-xs text-slate-500 italic">
                  No citations available for this question.
                </p>
              )}
            </div>
          );
        })}
      </div>
    );
  };

  return (
    <BackgroundBeamsWithCollision className="h-screen w-screen items-start justify-start">
      <div className="h-screen w-full flex flex-col text-slate-100 overflow-hidden">
        <header className="flex items-center justify-between border-b border-white/10 px-6 lg:px-10 py-3 bg-neutral-950/90 backdrop-blur-md sticky top-0 z-50 h-14">
          <div className="flex items-center gap-3">
            <div className="size-8 rounded-lg bg-slate-200 text-slate-900 flex items-center justify-center font-bold">
              Q
            </div>
            <h2 className="text-slate-100 text-lg font-semibold tracking-tight">
              QuestGen <span className="text-slate-400 text-xs ml-2">Agent</span>
            </h2>
          </div>
          <nav className="hidden md:flex items-center gap-6 text-xs text-slate-400">
            <Link className="hover:text-slate-200" href="/">Home</Link>
            <Link className="hover:text-slate-200" href="/chat">PDF Ingest</Link>
            <span className="text-slate-600">History</span>
          </nav>
          <div className="hidden sm:flex items-center gap-3 text-xs text-slate-400">
            <span className="rounded-full border border-white/10 px-2 py-1">Pro</span>
            <div className="size-8 rounded-full bg-slate-800 border border-white/10" />
          </div>
        </header>

        <main className="flex-1 min-h-0 h-[calc(100vh-56px)] flex w-full overflow-hidden">
          <aside className="w-72 shrink-0 border-r border-white/5 bg-neutral-950/60 hidden lg:flex flex-col p-3 gap-3 h-full overflow-y-auto chat-scrollbar">
            <div className="flex items-center gap-2 px-1">
              <span className="text-slate-400 text-sm"></span>
              <h3 className="text-base font-semibold text-slate-100">Agent Configuration</h3>
            </div>

            <div className="rounded-xl p-3 flex flex-col gap-3 border border-white/5 bg-white/[0.02]">
              <label className="flex flex-col gap-2">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-400">
                  Knowledge Base
                </span>
                <div className="relative">
                  <select
                    value={jobId}
                    onChange={(e) => {
                      const nextJobId = e.target.value;
                      setJobId(nextJobId);
                      localStorage.setItem("questgen_job_id", nextJobId);
                      const matched = books.find(
                        (book) => book.job_id === nextJobId
                      );
                      const nextTitle = matched?.title || "";
                      setBookTitle(nextTitle);
                      localStorage.setItem("questgen_book_title", nextTitle);
                    }}
                    className="w-full appearance-none bg-black/40 border border-white/10 rounded-xl px-3 py-2 text-xs focus:ring-2 focus:ring-blue-400/40 focus:border-blue-300 outline-none transition-all"
                    disabled={booksLoading || books.length === 0}
                  >
                    <option value="">
                      {booksLoading
                        ? "Loading books..."
                        : books.length
                          ? "Select a ready book"
                          : "No books indexed yet"}
                    </option>
                    {books.map((book) => {
                      const isReady =
                        Boolean(book.has_chunks) &&
                        (!book.status || book.status === "completed");
                      const suffix = isReady
                        ? ""
                        : book.status === "failed"
                          ? " (failed)"
                          : book.progress
                            ? ` (indexing ${book.progress}%)`
                            : " (indexing)";
                      return (
                        <option
                          key={book.job_id}
                          value={book.job_id}
                          disabled={!isReady}
                        >
                          {`${book.title}${suffix}`}
                        </option>
                      );
                    })}
                  </select>
                </div>
                {booksError && (
                  <p className="text-xs text-red-400">{booksError}</p>
                )}
              </label>
              <div className="grid grid-cols-2 gap-3">
                <label className="flex flex-col gap-1.5">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                    Language
                  </span>
                  <select
                    value={language}
                    onChange={(e) => setLanguage(e.target.value)}
                    className="bg-black/40 border border-white/10 rounded-lg px-3 py-2 text-xs focus:border-blue-300 outline-none"
                  >
                    <option value="en">English</option>
                    <option value="hi">Hindi</option>
                    <option value="mr">Marathi</option>
                    <option value="ta">Tamil</option>
                  </select>
                </label>
                <label className="flex flex-col gap-1.5">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                    Difficulty
                  </span>
                  <select
                    value={difficulty}
                    onChange={(e) => setDifficulty(e.target.value)}
                    className="bg-black/40 border border-white/10 rounded-lg px-3 py-2 text-xs focus:border-blue-300 outline-none"
                  >
                    <option value="easy">Easy</option>
                    <option value="medium">Medium</option>
                    <option value="hard">Hard</option>
                  </select>
                </label>
              </div>
              <label className="flex flex-col gap-1.5">
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  AI Engine
                </span>
                <select
                  value={provider}
                  onChange={(e) => setProvider(e.target.value as "openai" | "gemini")}
                  className="bg-black/40 border border-white/10 rounded-lg px-3 py-2 text-xs focus:border-blue-300 outline-none"
                >
                  <option value="openai">OpenAI</option>
                  <option value="gemini">Gemini</option>
                </select>
              </label>
            </div>

            <div className="rounded-xl p-3 flex flex-col gap-3 border border-white/5 bg-white/[0.02]">
              <label className="flex flex-col gap-1.5">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-400">
                  Bloom&apos;s Taxonomy
                </span>
                <select
                  value={bloomLevel}
                  onChange={(e) => setBloomLevel(e.target.value)}
                  className="bg-black/40 border border-white/10 rounded-lg px-3 py-2 text-xs focus:border-blue-300 outline-none"
                >
                  <option value="remember">Remember</option>
                  <option value="understand">Understand</option>
                  <option value="apply">Apply</option>
                  <option value="analyze">Analyze</option>
                  <option value="evaluate">Evaluate</option>
                  <option value="create">Create</option>
                </select>
              </label>
              <label className="flex flex-col gap-1.5">
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  Question Count
                </span>
                <Inputp
                  type="number"
                  min={1}
                  max={50}
                  value={questionCount}
                  onChange={(e) => setQuestionCount(Number(e.target.value) || 1)}
                  className="h-9 bg-neutral-950/60 border-white/10 text-xs"
                />
              </label>
              <label className="flex flex-col gap-1.5">
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  Target Audience
                </span>
                <Input
                  value={targetAudience}
                  onChange={(e) => setTargetAudience(e.target.value)}
                  placeholder="e.g. MBA students"
                  className="h-9 bg-neutral-950/60 border-white/10 text-xs"
                />
              </label>
            </div>

            <div className="rounded-xl p-3 flex flex-col gap-3 border border-white/5 bg-white/[0.02]">
              <label className="flex flex-col gap-1.5">
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  Chapter / Topic
                </span>
                <Input
                  value={chapterTopic}
                  onChange={(e) => setChapterTopic(e.target.value)}
                  placeholder="e.g. Placement companies"
                  className="h-9 bg-neutral-950/60 border-white/10 text-xs"
                />
              </label>
              <label className="flex flex-col gap-1.5">
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                  Question Types
                </span>
                <div className="grid grid-cols-2 gap-2 text-[10px] text-slate-300">
                  {questionTypeOptions.map((option) => (
                    <label
                      key={option.value}
                      className="flex items-center gap-2 rounded-md border border-white/10 bg-neutral-950/50 px-2 py-1 transition hover:border-blue-400/40"
                    >
                      <input
                        type="checkbox"
                        checked={questionTypes.includes(option.value)}
                        className={checkboxClassName}
                        onChange={(e) => {
                          if (e.target.checked) {
                            setQuestionTypes((prev) => [...prev, option.value]);
                          } else {
                            setQuestionTypes((prev) =>
                              prev.filter((item) => item !== option.value)
                            );
                          }
                        }}
                      />
                      {option.label}
                    </label>
                  ))}
                </div>
              </label>
            </div>

            <div className="mt-auto pt-1">
              <div className="text-[10px] text-slate-500">
                QuestGen AI may produce inaccurate citations. Please verify critical data.
              </div>
            </div>
          </aside>

          <section className="flex-1 flex w-full min-h-0 flex-col bg-neutral-950 relative overflow-hidden">
            <div className="absolute top-[-10%] right-[-5%] w-[40%] h-[40%] bg-blue-500/10 rounded-full blur-[120px] pointer-events-none"></div>
            <div className="absolute bottom-[5%] left-[-5%] w-[30%] h-[30%] bg-indigo-500/10 rounded-full blur-[100px] pointer-events-none"></div>
            <AnimatePresence>
              {showWelcome && (
                <motion.div
                  key="welcome-overlay"
                  initial={{ opacity: 0, scale: 0.98 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.98 }}
                  transition={{ duration: 0.6, ease: "easeOut" }}
                  className="absolute inset-0 flex items-center justify-center z-20 pointer-events-none"
                >
                  <motion.div
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -10 }}
                    transition={{ duration: 0.6 }}
                    className="text-center px-6"
                  >
                    <p className="text-3xl sm:text-4xl lg:text-5xl font-semibold tracking-wide text-slate-100">
                      Welcome Dr. Shashi
                    </p>
                    <p className="mt-2 text-xs sm:text-sm text-slate-400 uppercase tracking-[0.35em]">
                      QuestGen Agent
                    </p>
                  </motion.div>
                </motion.div>
              )}
            </AnimatePresence>

            <div
              className="flex-1 overflow-y-auto p-6 lg:p-10 space-y-8 chat-scrollbar scroll-smooth pr-4 pb-32"
              ref={contentRef}
            >
              {messages.length === 0 && (
                <div className="glass-panel rounded-2xl p-6 text-slate-200 leading-relaxed shadow-sm max-w-3xl">
                  <p className="text-sm">
                    Start chatting with the agent. It will use the selectors on the left
                    and can ask for missing info.
                  </p>
                </div>
              )}
              {error && <p className="text-sm text-red-400 mb-3">{error}</p>}

              {messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex gap-4 mx-auto w-full ${
                    msg.role === "user" ? "flex-row-reverse" : ""
                  }`}
                >
                  <div className="size-8 rounded-lg border border-white/10 bg-slate-900 flex items-center justify-center text-blue-200 shrink-0 mt-1">
                    {msg.role === "user" ? "U" : "AI"}
                  </div>
                  <div className={`flex-1 ${msg.role === "user" ? "text-right" : ""}`}>
                    <div
                      className={`inline-block rounded-2xl px-5 py-3 text-sm shadow-sm ${
                        msg.role === "user"
                          ? "bg-white/5 border border-white/10 text-slate-200"
                          : "glass-panel text-slate-200"
                      }`}
                    >
                      {msg.role === "assistant" ? (
                        <div className="space-y-4">
                          <div className="prose prose-invert max-w-none text-sm">
                            <ReactMarkdown {...markdownProps}>
                              {msg.content}
                            </ReactMarkdown>
                          </div>
                          {msg.structured && renderStructured(msg.structured)}
                        </div>
                      ) : (
                        <p className="whitespace-pre-wrap">{msg.content}</p>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>

            <div className="sticky bottom-0 left-0 right-0 p-6 lg:px-10 pb-6 bg-gradient-to-t from-neutral-950 via-neutral-950/90 to-transparent">
              <div className="w-full glass-panel rounded-2xl p-2 shadow-2xl border-blue-500/10">
                <div className="flex items-center gap-2 px-3 py-1 border-b border-white/10 mb-1">
                  <div className="flex items-center gap-4">
                    <button
                      type="button"
                      onClick={() => setSpeechEnabled((prev) => !prev)}
                      className="flex items-center gap-2 text-[10px] font-bold text-slate-400 hover:text-blue-200 uppercase"
                    >
                      {speechEnabled ? "Voice On" : "Voice Off"}
                    </button>
                    <button
                      type="button"
                      onClick={toggleListening}
                      className="flex items-center gap-2 text-[10px] font-bold text-slate-400 hover:text-blue-200 uppercase"
                    >
                      {isListening ? "Stop" : "Speak"}
                    </button>
                    <button
                      type="button"
                      onClick={() => setTechnicalMode((prev) => !prev)}
                      className="flex items-center gap-2 text-[10px] font-bold text-slate-400 hover:text-blue-200 uppercase"
                      aria-pressed={technicalMode}
                    >
                      Technical
                      <span
                        className={`relative inline-flex h-4 w-8 items-center rounded-full transition ${
                          technicalMode ? "bg-blue-400/80" : "bg-white/10"
                        }`}
                      >
                        <span
                          className={`inline-block h-3 w-3 transform rounded-full bg-white transition ${
                            technicalMode ? "translate-x-4" : "translate-x-1"
                          }`}
                        />
                      </span>
                    </button>
                  </div>
                </div>
                <form
                  onSubmit={handleSubmit}
                  className="flex items-center gap-3 px-2"
                >
                  <Inputp
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    placeholder="Ask QuestGen to modify, explain, or generate more..."
                    containerClassName="flex-1 max-w-[960px]"
                    className="w-full bg-transparent border-none focus:ring-0 text-slate-100 placeholder:text-slate-600 text-base h-24 px-4 py-4"
                    disabled={isStreaming}
                  />
                  <button
                    type="submit"
                    disabled={isStreaming}
                    className="min-w-[160px] h-24 rounded-full text-sm font-semibold bg-blue-300 text-slate-900 shadow-md"
                  >
                    Send
                  </button>
                </form>
              </div>
              <p className="text-center text-[10px] text-slate-600 mt-4">
                QuestGen AI may produce inaccurate citations. Please verify critical data.
              </p>
            </div>
          </section>
        </main>
      </div>
    </BackgroundBeamsWithCollision>
  );
}

export default AgentPage;
