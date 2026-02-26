"use client";

import { InteractiveHoverButton } from "@/components/eldoraui/interactivebutton";
import { Inputp } from "@/components/ui/apikeyinput";
import { ColourfulText } from "@/components/ui/colourful-text";
import { FileUpload } from "@/components/ui/file-upload";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { MainMenusGradientCard } from "@/components/eldoraui/animatedcard";
import { ArrowButton } from "@/components/eldoraui/arrowbutton";
import { Credits } from "@/components/Credits";
import Link from "next/link";
import { motion, AnimatePresence } from "framer-motion";
import ReactMarkdown from "react-markdown";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import React, { useState, useEffect, useRef, useMemo } from "react";
import { ChevronDown } from "lucide-react";

function Page() {
  const [files, setFiles] = useState<File[]>([]);
  const [questionHeader, setQuestionHeader] = useState("");
  const [questionDescription, setQuestionDescription] = useState("");
  const [bookTitle, setBookTitle] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [modelName, setModelName] = useState("");
  const [provider, setProvider] = useState<"openai" | "gemini">("openai");
  const [language, setLanguage] = useState("en");
  const [difficulty, setDifficulty] = useState("medium");
  const [bloomLevel, setBloomLevel] = useState("apply");
  const [questionTypes, setQuestionTypes] = useState<string[]>(["mcq"]);
  const [questionCount, setQuestionCount] = useState(10);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [isFormSubmitted, setIsFormSubmitted] = useState(false);
  const [isAnimating, setIsAnimating] = useState(false);
  const [generatedContent, setGeneratedContent] = useState("");
  const [isGenerating, setIsGenerating] = useState(false);
  const [jobId, setJobId] = useState("");
  const [jobStatus, setJobStatus] = useState<{
    status: string;
    progress: number;
    error?: string | null;
  } | null>(null);
  const [structuredResult, setStructuredResult] = useState<any | null>(null);
  const [editMessage, setEditMessage] = useState("");
  const [conversationState, setConversationState] = useState<{
    messages: { role: "user" | "assistant"; content: string }[];
    last_output: any | null;
  }>({ messages: [], last_output: null });
  const streamControllerRef = useRef<AbortController | null>(null);
  const [typingText, setTypingText] = useState("");
  const [isTypingComplete, setIsTypingComplete] = useState(false);
  const [displayedContentLength, setDisplayedContentLength] = useState(0);
  const typingSpeed = 5; // Characters per frame
  const typingInterval = useRef<NodeJS.Timeout | null>(null);
  const [showScrollButton, setShowScrollButton] = useState(false);
  const contentRef = useRef<HTMLDivElement>(null);
  const lastScrollPosition = useRef(0);
  const scrolling = useRef(false);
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

  const handleFileUpload = (files: File[]) => {
    setFiles(files);
    log("file upload", { count: files.length });
    if (!bookTitle && files.length === 1) {
      const name = files[0].name.replace(/\.[^/.]+$/, "");
      setBookTitle(name);
      localStorage.setItem("questgen_book_title", name);
    }
  };

  const rawApiBase =
    process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000";
  const apiBase = rawApiBase.replace(/\/v1\/?$/, "").replace(/\/$/, "");

  const logPrefix = "[QuestGen UI]";
  const log = (...args: unknown[]) => console.info(logPrefix, ...args);
  const logWarn = (...args: unknown[]) => console.warn(logPrefix, ...args);
  const logError = (...args: unknown[]) => console.error(logPrefix, ...args);

  const questionTypeOptions = [
    { value: "mcq", label: "MCQ" },
    { value: "true_false", label: "True/False" },
    { value: "short_answer", label: "Short Answer" },
    { value: "long_answer", label: "Long Answer" },
    { value: "case_based", label: "Case Based" },
    { value: "analytical", label: "Analytical" },
  ];

  const cleanupStream = () => {
    if (streamControllerRef.current) {
      streamControllerRef.current.abort();
      streamControllerRef.current = null;
    }
  };

  useEffect(() => {
    log("chat page loaded", { apiBase });
  }, [apiBase]);

  useEffect(() => {
    return () => {
      cleanupStream();
    };
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    // Validate inputs
    if (!questionHeader.trim()) {
      logWarn("submit blocked: missing questionHeader");
      setError("Question header is required");
      return;
    }

    if (!questionDescription.trim()) {
      logWarn("submit blocked: missing questionDescription");
      setError("Question description is required");
      return;
    }

    if (files.length === 0) {
      logWarn("submit blocked: no files uploaded");
      setError("Please upload at least one file");
      return;
    }
    if (questionTypes.length === 0) {
      logWarn("submit blocked: no questionTypes selected");
      setError("Please select at least one question type");
      return;
    }

    setIsLoading(true);
    setError("");
    setStructuredResult(null);
    setGeneratedContent("");
    setDisplayedContentLength(0);
    setTypingText("");
    setIsTypingComplete(false);
    setConversationState({ messages: [], last_output: null });
    setJobStatus(null);
    cleanupStream();

    try {
      log("ingest submit", {
        files: files.length,
        provider,
        language,
        difficulty,
        bloomLevel,
        questionTypes,
        questionCount,
      });
      const formData = new FormData();
      files.forEach((file) => {
        formData.append("files", file);
      });

      const ingestUrl = `${apiBase}/v1/ingest?provider=${provider}&book_title=${encodeURIComponent(
        bookTitle || ""
      )}`;
      const response = await fetch(
        ingestUrl,
        {
          method: "POST",
          body: formData,
        }
      );
      log("ingest response", { status: response.status, ok: response.ok });

      if (!response.ok) {
        const errorData = await response.json();
        logError("ingest failed", errorData);
        throw new Error(errorData.detail || "Failed to ingest files");
      }

      const data = await response.json();
      log("ingest started", { jobId: data.job_id, status: data.status });
      setJobId(data.job_id);
      localStorage.setItem("questgen_job_id", data.job_id);
      setJobStatus({ status: data.status, progress: 0 });

      await pollIngestStatus(data.job_id);
      await startAgentStream({
        jobId: data.job_id,
        userMessage: questionDescription,
        conversationOverride: { messages: [], last_output: null },
      });
    } catch (err: unknown) {
      logError("ingest submit error", err);
      setError(
        err instanceof Error
          ? err.message
          : "Something went wrong. Please try again."
      );
      setIsLoading(false);
    }
  };

  const pollIngestStatus = async (ingestJobId: string) => {
    let status = "queued";
    while (status !== "completed") {
      const response = await fetch(`${apiBase}/v1/ingest/${ingestJobId}`);
      if (!response.ok) {
        logError("ingest status fetch failed", response.status);
        throw new Error("Failed to check ingest status");
      }
      const data = await response.json();
      log("ingest status", {
        jobId: ingestJobId,
        status: data.status,
        progress: data.progress,
      });
      setJobStatus(data);
      status = data.status;
      if (status === "failed") {
        throw new Error(data.error || "Ingest failed");
      }
      if (status !== "completed") {
        await new Promise((resolve) => setTimeout(resolve, 1500));
      }
    }
  };

  const startAgentStream = async ({
    jobId: ingestJobId,
    userMessage,
    conversationOverride,
  }: {
    jobId: string;
    userMessage: string;
    conversationOverride?: {
      messages: { role: "user" | "assistant"; content: string }[];
      last_output: any | null;
    };
  }) => {
    setGeneratedContent("");
    setDisplayedContentLength(0);
    setTypingText("");
    setIsTypingComplete(false);
    setStructuredResult(null);
    setIsGenerating(true);
    setError("");
    cleanupStream();

    const controller = new AbortController();
    streamControllerRef.current = controller;

    const baseConversation = conversationOverride || conversationState;
    const nextMessages = [
      ...baseConversation.messages,
      { role: "user" as const, content: userMessage },
    ];
    setConversationState({
      ...baseConversation,
      messages: nextMessages,
    });

    const payload = {
      job_id: ingestJobId,
      question_header: questionHeader,
      question_description: questionDescription,
      user_message: userMessage,
      provider,
      model: modelName || undefined,
      language,
      difficulty,
      bloom_level: bloomLevel,
      question_types: questionTypes,
      question_count: questionCount,
      api_key: apiKey || undefined,
      conversation_state: {
        messages: nextMessages,
        last_output: baseConversation.last_output,
      },
    };

    try {
      log("agent stream start", {
        jobId: ingestJobId,
        provider,
        language,
        difficulty,
        bloomLevel,
        questionTypes,
        questionCount,
      });
      const response = await fetch(`${apiBase}/v1/agent/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      log("agent stream response", { status: response.status, ok: response.ok });

      if (!response.ok) {
        const errorData = await response.json();
        logError("agent stream failed", errorData);
        throw new Error(errorData.detail || "Failed to start generation");
      }

      const reader = response.body?.getReader();
      if (!reader) {
        throw new Error("No response stream available");
      }

      const decoder = new TextDecoder();
      let buffer = "";
      let hasStarted = false;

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
            if (!hasStarted && event.type === "token") {
              hasStarted = true;
              setIsAnimating(true);
              setTimeout(() => {
                setIsFormSubmitted(true);
                setIsAnimating(false);
                setIsLoading(false);
                setTimeout(() => scrollToBottom(), 100);
              }, 300);
            }
            handleStreamEvent(event);
          } catch (e) {
            logError("Failed to parse stream event:", e);
          }
        }
      }
    } catch (err) {
      logError("agent stream error", err);
      setIsGenerating(false);
      setIsLoading(false);
      cleanupStream();
      throw err;
    }

    setIsGenerating(false);
    cleanupStream();
  };

  const handleStreamEvent = (event: any) => {
    if (event.type === "error") {
      setError(event.content || "Server error");
      setIsGenerating(false);
      setIsLoading(false);
      return;
    }

    if (event.type === "token") {
      setGeneratedContent((prev) => prev + event.content);
      requestAnimationFrame(() => {
        if (isGenerating) scrollToBottom();
      });
      return;
    }

    if (event.type === "final") {
      if (!isFormSubmitted) {
        setIsFormSubmitted(true);
        setIsLoading(false);
      }
      setStructuredResult(event.content);
      setConversationState((prev) => ({
        messages: [
          ...prev.messages,
          { role: "assistant", content: JSON.stringify(event.content) },
        ],
        last_output: event.content,
      }));
      setIsGenerating(false);
      setIsLoading(false);
    }
  };

  const handleGoBack = () => {
    cleanupStream();
    setIsAnimating(true);
    setTimeout(() => {
      setIsFormSubmitted(false);
      setIsAnimating(false);
      setGeneratedContent("");
      setIsGenerating(false);
      setStructuredResult(null);
      setConversationState({ messages: [], last_output: null });
      setJobId("");
      setJobStatus(null);
    }, 500);
  };

  const handleEditSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editMessage.trim()) return;
    if (!jobId) {
      setError("No indexed document available. Please upload a file first.");
      return;
    }
    setError("");
    try {
      await startAgentStream({ jobId, userMessage: editMessage });
      setEditMessage("");
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? err.message
          : "Failed to process the edit request."
      );
    }
  };

  // Effect to animate typing when content is received
  useEffect(() => {
    if (!generatedContent || !isFormSubmitted || isGenerating) return;

    // Clear any existing interval
    if (typingInterval.current) {
      clearInterval(typingInterval.current);
    }

    setIsTypingComplete(false);

    // Start the typing animation
    typingInterval.current = setInterval(() => {
      setDisplayedContentLength((prev) => {
        if (prev + typingSpeed >= generatedContent.length) {
          clearInterval(typingInterval.current!);
          setIsTypingComplete(true);
          return generatedContent.length;
        }
        return prev + typingSpeed;
      });
    }, 10);

    return () => {
      if (typingInterval.current) {
        clearInterval(typingInterval.current);
      }
    };
  }, [generatedContent, isFormSubmitted, isGenerating]);

  // Update typing text when content length changes
  useEffect(() => {
    setTypingText(generatedContent.substring(0, displayedContentLength));
  }, [displayedContentLength, generatedContent]);

  // Function to handle scrolling to bottom with smooth animation
  const scrollToBottom = () => {
    if (contentRef.current && !scrolling.current) {
      scrolling.current = true;

      // Smooth scroll to bottom
      contentRef.current.scrollTo({
        top: contentRef.current.scrollHeight,
        behavior: "smooth",
      });

      // Reset scrolling flag after animation completes
      setTimeout(() => {
        scrolling.current = false;

        // Double check we're at bottom (handles very fast content updates)
        if (contentRef.current && isGenerating) {
          const { scrollTop, scrollHeight, clientHeight } = contentRef.current;
          if (scrollHeight - scrollTop - clientHeight > 50) {
            contentRef.current.scrollTop = contentRef.current.scrollHeight;
          }
        }
      }, 300);
    }
  };

  const renderStructuredResult = () => {
    if (!structuredResult) return null;

    const questions = structuredResult.questions || [];
    const authors = structuredResult.authors || [];

    return (
      <div className="space-y-4">
        {authors.length > 0 && (
          <p className="text-xs text-neutral-400">
            Authors: {authors.join(", ")}
          </p>
        )}
        {structuredResult.demo_presented_by && (
          <p className="text-xs text-neutral-400">
            Demo presented by: {structuredResult.demo_presented_by}
          </p>
        )}
        {structuredResult.summary && (
          <div className="prose prose-invert max-w-none text-sm text-neutral-300">
            <ReactMarkdown {...markdownProps}>
              {structuredResult.summary}
            </ReactMarkdown>
          </div>
        )}
        {questions.map((question: any, index: number) => (
          <div
            key={question.id || index}
            className="rounded-md border border-neutral-700 p-4"
          >
            <div className="flex flex-wrap gap-2 text-xs text-neutral-400 mb-2">
              <span>Type: {question.type}</span>
              <span>Difficulty: {question.difficulty}</span>
              <span>Bloom: {question.bloom}</span>
            </div>
            <div className="font-medium text-neutral-100 space-y-1">
              <span className="text-xs uppercase tracking-wide text-neutral-400">
                Question {index + 1}
              </span>
              <div className="prose prose-invert max-w-none text-sm">
                <ReactMarkdown {...markdownProps}>
                  {question.question}
                </ReactMarkdown>
              </div>
            </div>
            {question.options && question.options.length > 0 && (
              <ul className="list-disc ml-5 mt-2 text-neutral-200">
                {question.options.map((option: string, idx: number) => (
                  <li key={idx}>
                    <ReactMarkdown
                      {...markdownProps}
                      components={inlineMarkdownComponents}
                    >
                      {option}
                    </ReactMarkdown>
                  </li>
                ))}
              </ul>
            )}
            {question.answer && (
              <p className="mt-2 text-sm text-green-400">
                Answer:{" "}
                <span className="text-green-300">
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
              <details className="mt-2 text-sm text-neutral-300">
                <summary className="cursor-pointer">
                  View explanation
                </summary>
                <div className="mt-2 prose prose-invert max-w-none text-sm">
                  <ReactMarkdown {...markdownProps}>
                    {question.explanation}
                  </ReactMarkdown>
                </div>
              </details>
            )}
            {question.citations && question.citations.length > 0 && (
              <details className="mt-2 text-sm text-neutral-300">
                <summary className="cursor-pointer">
                  View citations
                </summary>
                <ul className="mt-2 list-disc ml-5">
                  {question.citations.map((cite: any, idx: number) => (
                    <li key={idx}>
                      Chunk: {cite.chunk_id} | Page: {cite.page || "N/A"} |{" "}
                      Section: {cite.section || "N/A"}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        ))}
      </div>
    );
  };

  // Enhanced effect to monitor content changes and auto-scroll during generation
  useEffect(() => {
    if (isGenerating && contentRef.current) {
      // Store last scroll position
      lastScrollPosition.current = contentRef.current.scrollHeight;

      // Use requestAnimationFrame for smoother updates
      requestAnimationFrame(() => {
        scrollToBottom();
      });
    }
  }, [generatedContent, isGenerating]);

  // Handle auto-scrolling when typing animation advances
  useEffect(() => {
    if (isGenerating && contentRef.current && typingText) {
      // Only auto-scroll if user hasn't manually scrolled up
      const { scrollTop, scrollHeight, clientHeight } = contentRef.current;
      const isNearBottom = scrollHeight - scrollTop - clientHeight < 100;

      if (isNearBottom) {
        requestAnimationFrame(() => {
          scrollToBottom();
        });
      }
    }
  }, [typingText, isGenerating]);

  // Check if scroll button should be shown
  const handleContentScroll = () => {
    if (!contentRef.current) return;

    const { scrollHeight, clientHeight } = contentRef.current;

    setShowScrollButton(scrollHeight > clientHeight + 20);
  };

  // Add scroll event listener
  useEffect(() => {
    const currentRef = contentRef.current;
    if (currentRef) {
      currentRef.addEventListener("scroll", handleContentScroll);
      // Initial check
      handleContentScroll();
    }

    return () => {
      if (currentRef) {
        currentRef.removeEventListener("scroll", handleContentScroll);
      }
    };
  }, [isFormSubmitted]);

  // Add an effect to check for scroll button visibility when content changes
  useEffect(() => {
    if (contentRef.current) {
      // Force recalculation of scroll button visibility when content changes
      setTimeout(handleContentScroll, 100);
    }
  }, [generatedContent, typingText]);

  // Render the content with animation
  const renderAnimatedContent = () => {
    if (isGenerating) {
      return (
        <div
          ref={contentRef}
          className="relative overflow-y-scroll overflow-x-hidden overflow-scrollbar-hidden max-h-[75vh] scroll-smooth"
        >
          <motion.p
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="mb-4"
          >
            Generating content based on your uploaded files...
          </motion.p>
          {jobStatus && (
            <p className="text-xs text-neutral-400 mb-3">
              Indexing status: {jobStatus.status} ({jobStatus.progress}%)
            </p>
          )}
          {generatedContent && (
            <motion.div
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.2 }}
              className="mt-4 border-t border-neutral-700 pt-4"
            >
              <p className="text-sm text-green-400 mb-2">
                Content generated so far:
              </p>
              <div className="prose prose-invert max-w-none">
                <ReactMarkdown {...markdownProps}>
                  {typingText}
                </ReactMarkdown>
                <motion.span
                  className="inline-block w-1 h-5 bg-blue-400 ml-0.5"
                  animate={{ opacity: [1, 0, 1] }}
                  transition={{ repeat: Infinity, duration: 1 }}
                />
              </div>
            </motion.div>
          )}

          {/* Floating scroll button */}
          {showScrollButton && (
            <motion.button
              initial={{ opacity: 0, scale: 0.8 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.8 }}
              onClick={scrollToBottom}
              className="fixed right-4 bottom-4 rounded-full bg-blue-600 hover:bg-blue-500 p-3 shadow-lg transition-colors z-50"
              aria-label="Scroll to bottom"
            >
              <ChevronDown className="h-5 w-5 text-white" />
            </motion.button>
          )}
        </div>
      );
    }

    if (!generatedContent) {
      return (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          className="text-yellow-400"
        >
          No content generated yet. There might have been an error.
          {error && <p className="text-red-400 mt-2">{error}</p>}
        </motion.div>
      );
    }

    return (
      <motion.div
        ref={contentRef}
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        className="w-full overflow-y-scroll overflow-x-hidden overflow-scrollbar-hidden max-h-[75vh] relative scroll-smooth"
        onScroll={handleContentScroll}
      >
        {structuredResult ? (
          <div className="max-w-none">{renderStructuredResult()}</div>
        ) : (
          <div className="prose prose-invert max-w-none">
            <ReactMarkdown {...markdownProps}>
              {typingText}
            </ReactMarkdown>
            {!isTypingComplete && (
              <motion.span
                className="inline-block w-1 h-5 bg-blue-400 ml-0.5"
                animate={{ opacity: [1, 0, 1] }}
                transition={{ repeat: Infinity, duration: 1 }}
              />
            )}
          </div>
        )}

        {/* Floating scroll button */}
        {showScrollButton && (
          <motion.button
            initial={{ opacity: 0, scale: 0.8 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.8 }}
            onClick={scrollToBottom}
            className="fixed right-4 bottom-4 rounded-full bg-neutral-600 hover:bg-neutral-400 p-3 shadow-lg transition-colors z-50"
            aria-label="Scroll to bottom"
          >
            <ChevronDown className="h-5 w-5 text-white" />
          </motion.button>
        )}
      </motion.div>
    );
  };

  return (
    <div className="bg-gradient-to-b from-neutral-950 via-neutral-950 to-neutral-900 min-h-screen text-neutral-100 transition-all duration-500">
      <div className="flex min-h-screen flex-col lg:flex-row">
        <aside className="w-full lg:max-w-[360px] border-b lg:border-b-0 lg:border-r border-neutral-800 bg-neutral-950/80 backdrop-blur">
          <div className="flex h-full flex-col lg:min-h-screen">
            <div className="px-6 py-6 border-b border-neutral-800">
              <Link href="/" className="inline-flex items-center text-3xl">
                <ColourfulText text="QuestGen" />
              </Link>
              <p className="text-xs text-neutral-400 mt-2">
                RAG-grounded assessments with live editing and citations.
              </p>
            </div>

            <div className="px-6 py-6 space-y-4 text-sm text-neutral-300">
              <div className="rounded-lg border border-neutral-800 bg-neutral-900/40 p-4">
                <p className="text-sm font-medium text-neutral-200">
                  Workflow
                </p>
                <div className="mt-2 space-y-2 text-xs text-neutral-400">
                  <p>1. Upload PDFs and add the book title.</p>
                  <p>2. Define the header and prompt.</p>
                  <p>3. Select levels, types, and count.</p>
                  <p>4. Generate and refine the paper.</p>
                </div>
              </div>

              {isFormSubmitted ? (
                <div className="rounded-lg border border-neutral-800 bg-neutral-900/40 p-4">
                  <p className="text-sm font-medium text-neutral-200">
                    Current run
                  </p>
                  <div className="mt-2 space-y-1 text-xs text-neutral-400">
                    <p>
                      Header:{" "}
                      {questionHeader.trim() ? questionHeader : "Not set"}
                    </p>
                    <p>
                      Description:{" "}
                      {questionDescription.trim()
                        ? questionDescription
                        : "Not set"}
                    </p>
                    <p>
                      Types: {questionTypes.length ? questionTypes.join(", ") : "None"}
                    </p>
                    <p>Count: {questionCount}</p>
                  </div>
                </div>
              ) : (
                <div className="rounded-lg border border-neutral-800 bg-neutral-900/40 p-4">
                  <p className="text-sm font-medium text-neutral-200">
                    Tips
                  </p>
                  <p className="mt-2 text-xs text-neutral-400">
                    Keep prompts concise and include the intended exam context.
                  </p>
                </div>
              )}
            </div>

            {isFormSubmitted && (
              <div className="px-6 pb-6">
                <div
                  onClick={handleGoBack}
                  className="flex items-center gap-3 text-sm text-neutral-200 hover:text-white cursor-pointer"
                >
                  <ArrowButton className="w-10 h-10" />
                  <span>Back to setup</span>
                </div>
              </div>
            )}

            <div className="mt-auto px-6 pb-6">
              <Credits />
            </div>
          </div>
        </aside>

        <main className="flex-1 px-4 sm:px-6 lg:px-10 py-8">
          <AnimatePresence mode="wait">
            {!isFormSubmitted ? (
              <motion.div
                key="form"
                initial={{ opacity: 0, y: 20 }}
                animate={{
                  opacity: isAnimating ? 0 : 1,
                  y: isAnimating ? -20 : 0,
                  scale: isAnimating ? 0.95 : 1,
                }}
                exit={{ opacity: 0, y: -20 }}
                transition={{ duration: 0.4 }}
                className="w-full"
              >
                <form
                  onSubmit={handleSubmit}
                  className="flex w-full max-w-5xl mx-auto flex-col gap-6"
                >
                  {error && (
                    <div className="w-full p-4 bg-red-500/20 border border-red-500 rounded-md text-red-100">
                      {error}
                    </div>
                  )}

                  <div className="w-full border border-dashed border-neutral-700 rounded-lg overflow-hidden">
                    <FileUpload onChange={handleFileUpload} />
                    {files.length > 0 && (
                      <div className="p-4 text-sm text-neutral-300">
                        {files.length} file(s) selected
                      </div>
                    )}
                  </div>

                  <div className="w-full">
                    <Label className="text-2xl " htmlFor="questionHeader">
                      Question Header Section
                    </Label>
                    <div className="grid grid-cols-2 md:grid-cols-3 gap-1 text-xs text-neutral-300 my-1">
                      <div>- Institution Name</div>
                      <div>- Exam Type</div>
                      <div>- Course Name</div>
                      <div>- Course Code</div>
                      <div>- Semester</div>
                      <div>- Duration/Marks</div>
                    </div>
                    <Input
                      id="questionHeader"
                      value={questionHeader}
                      onChange={(e) => setQuestionHeader(e.target.value)}
                      placeholder="Enter the Question Header"
                      className="h-16 mt-2 placeholder:w-[19%] placeholder:text-lg"
                    />
                  </div>

                  <div className="w-full">
                    <Label className="text-2xl" htmlFor="bookTitle">
                      Book Title
                    </Label>
                    <Input
                      id="bookTitle"
                      value={bookTitle}
                      onChange={(e) => {
                        setBookTitle(e.target.value);
                        localStorage.setItem(
                          "questgen_book_title",
                          e.target.value
                        );
                      }}
                      placeholder="e.g., Indian Polity 8th Edition by M. Laxmikanth"
                      className="h-12 mt-2 placeholder:text-lg"
                    />
                  </div>

                  <div className="w-full">
                    <Label className="text-2xl" htmlFor="questionDescription">
                      Question Description
                    </Label>
                    <Input
                      id="questionDescription"
                      value={questionDescription}
                      onChange={(e) => setQuestionDescription(e.target.value)}
                      placeholder="Enter Brief Description of the Question"
                      className="h-20 mt-2 placeholder:text-lg"
                    />
                  </div>

                  <div className="w-full grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div>
                      <Label className="text-lg">Provider</Label>
                      <select
                        value={provider}
                        onChange={(e) =>
                          setProvider(e.target.value as "openai" | "gemini")
                        }
                        className="w-full h-12 mt-2 bg-neutral-900 border border-neutral-700 text-neutral-200 rounded-md px-3"
                      >
                        <option value="openai">OpenAI</option>
                        <option value="gemini">Gemini</option>
                      </select>
                    </div>
                    <div>
                      <Label className="text-lg">Language</Label>
                      <select
                        value={language}
                        onChange={(e) => setLanguage(e.target.value)}
                        className="w-full h-12 mt-2 bg-neutral-900 border border-neutral-700 text-neutral-200 rounded-md px-3"
                      >
                        <option value="en">English</option>
                        <option value="hi">Hindi</option>
                        <option value="mr">Marathi</option>
                        <option value="ta">Tamil</option>
                      </select>
                    </div>
                    <div>
                      <Label className="text-lg">Difficulty</Label>
                      <select
                        value={difficulty}
                        onChange={(e) => setDifficulty(e.target.value)}
                        className="w-full h-12 mt-2 bg-neutral-900 border border-neutral-700 text-neutral-200 rounded-md px-3"
                      >
                        <option value="easy">Easy</option>
                        <option value="medium">Medium</option>
                        <option value="hard">Hard</option>
                      </select>
                    </div>
                    <div>
                      <Label className="text-lg">Bloom Level</Label>
                      <select
                        value={bloomLevel}
                        onChange={(e) => setBloomLevel(e.target.value)}
                        className="w-full h-12 mt-2 bg-neutral-900 border border-neutral-700 text-neutral-200 rounded-md px-3"
                      >
                        <option value="remember">Remember</option>
                        <option value="understand">Understand</option>
                        <option value="apply">Apply</option>
                        <option value="analyze">Analyze</option>
                        <option value="evaluate">Evaluate</option>
                        <option value="create">Create</option>
                      </select>
                    </div>
                    <div>
                      <Label className="text-lg">Question Count</Label>
                      <Inputp
                        type="number"
                        min={1}
                        max={50}
                        value={questionCount}
                        onChange={(e) => {
                          const value = Number(e.target.value);
                          setQuestionCount(Number.isFinite(value) ? value : 1);
                        }}
                        className="h-12 mt-2"
                      />
                    </div>
                    <div>
                      <Label className="text-lg">Question Types</Label>
                      <div className="mt-2 grid grid-cols-2 gap-2 text-sm text-neutral-300">
                        {questionTypeOptions.map((option) => (
                          <label
                            key={option.value}
                            className="flex items-center gap-2"
                          >
                            <input
                              type="checkbox"
                              checked={questionTypes.includes(option.value)}
                              onChange={(e) => {
                                if (e.target.checked) {
                                  setQuestionTypes((prev) => [
                                    ...prev,
                                    option.value,
                                  ]);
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
                    </div>
                  </div>

                  <div className="w-full flex flex-col md:flex-row justify-between items-center gap-4">
                    <div className="w-full md:w-1/2 flex flex-col md:flex-row gap-4">
                      <Inputp
                        id="apiKey"
                        type="password"
                        value={apiKey}
                        onChange={(e) => setApiKey(e.target.value)}
                        placeholder="Optional API Key (uses backend env if empty)"
                        className="w-full"
                      />

                      <Inputp
                        id="modelName"
                        type="text"
                        value={modelName}
                        onChange={(e) => setModelName(e.target.value)}
                        placeholder="Optional Model Name"
                        className="w-full"
                      />
                    </div>

                    {!isLoading ? (
                      <button type="submit" className="w-full md:w-auto">
                        <InteractiveHoverButton
                          text="Generate Question Paper"
                          className="my-4 w-full"
                        />
                      </button>
                    ) : (
                      <motion.div
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        className="w-full md:w-auto p-4 text-center"
                      >
                        <div className="flex items-center justify-center space-x-2">
                          <div
                            className="w-3 h-3 rounded-full bg-blue-500 animate-bounce"
                            style={{ animationDelay: "0ms" }}
                          ></div>
                          <div
                            className="w-3 h-3 rounded-full bg-blue-500 animate-bounce"
                            style={{ animationDelay: "300ms" }}
                          ></div>
                          <div
                            className="w-3 h-3 rounded-full bg-blue-500 animate-bounce"
                            style={{ animationDelay: "600ms" }}
                          ></div>
                        </div>
                        <p className="text-neutral-300 mt-3">
                          Generating, please wait...
                        </p>
                      </motion.div>
                    )}
                  </div>
                </form>
              </motion.div>
            ) : (
              <motion.div
                key="results"
                initial={{ opacity: 0, y: 20 }}
                animate={{
                  opacity: isAnimating ? 0 : 1,
                  y: isAnimating ? 20 : 0,
                }}
                exit={{ opacity: 0, y: 20 }}
                transition={{ duration: 0.4 }}
                className="w-full"
              >
                <div className="mx-auto w-full max-w-5xl">
                  <MainMenusGradientCard
                    className="p-4 text-xl backdrop-blur-sm"
                    description={`Based on:\n${questionHeader}\n\n${questionDescription}`}
                    title={
                      isGenerating
                        ? "Generating Your Question Paper..."
                        : "Generated Question Paper"
                    }
                  >
                    {renderAnimatedContent()}
                    <form
                      onSubmit={handleEditSubmit}
                      className="mt-4 flex flex-col md:flex-row gap-2"
                    >
                      <Input
                        value={editMessage}
                        onChange={(e) => setEditMessage(e.target.value)}
                        placeholder="Ask to increase difficulty, translate, add MCQs..."
                        className="flex-1 h-12"
                      />
                      <button
                        type="submit"
                        disabled={isGenerating}
                        className="px-4 h-12 rounded-md bg-blue-600 hover:bg-blue-500 disabled:bg-neutral-700"
                      >
                        Apply
                      </button>
                    </form>
                  </MainMenusGradientCard>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </main>
      </div>
    </div>
  );
}

export default Page;
