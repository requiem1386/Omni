"use client";

import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowLeft,
  ArrowUp,
  BookOpen,
  Check,
  CheckCheck,
  CircleAlert,
  Clock3,
  Copy,
  Download,
  ExternalLink,
  FileOutput,
  FilePlus2,
  FileText,
  Globe2,
  Image as ImageIcon,
  Loader2,
  MessageSquareText,
  Paperclip,
  Plus,
  RefreshCw,
  Trash2,
  Search,
  Sparkles,
  Video,
  WandSparkles,
  X,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { useRouter } from "next/navigation";
import { consumeVoiceAgentCommand, announceVoiceResponse } from "@/lib/voice-command";
import Link from "next/link";
import { api, apiBlob, getAccessToken } from "@/lib/api";
import styles from "./creative-studio-workspace.module.css";

type StudioMode = "content" | "research";

type Source = {
  id?: string | number;
  title?: string;
  url?: string;
  characters?: number;
};

type StudioMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  mode: StudioMode;
  time: string;
  sources?: Source[];
  failed?: boolean;
  tool?: "image" | "document" | "pdf";
  mediaAssetId?: string;
  mediaAssetIds?: string[];
  documentFileUrl?: string;
  documentFilename?: string;
};

type ToolResponse = Record<string, unknown>;

type CreativeMediaAsset = {
  id: string;
  media_type: "image" | "video";
  file_url: string;
  prompt: string;
  provider: string;
  model: string;
  mime_type: string;
  file_size: number;
  width: number | null;
  height: number | null;
  duration: number | null;
  created_at: string;
};

type MediaListResponse = {
  count: number;
  results: CreativeMediaAsset[];
};

type MenuAction = {
  id: string;
  label: string;
  description: string;
  icon: typeof ImageIcon;
  available: boolean;
  mode?: StudioMode;
};

const menuActions: MenuAction[] = [
  {
    id: "image",
    label: "Image Generation",
    description: "Create images with AI",
    icon: ImageIcon,
    available: true,
  },
  {
    id: "video",
    label: "Video Generation",
    description: "Generate cinematic videos",
    icon: Video,
    available: false,
  },
  {
    id: "research",
    label: "Web Research",
    description: "Search and analyze sources",
    icon: Globe2,
    available: true,
    mode: "research",
  },
  {
    id: "document",
    label: "Document Creation",
    description: "Create and process documents",
    icon: FileText,
    available: true,
  },
  {
    id: "pdf",
    label: "PDF Creator",
    description: "Turn content into PDF",
    icon: FileOutput,
    available: true,
  },
];

const contentTypes = [
  "general",
  "article",
  "blog",
  "report",
  "email",
  "product_description",
  "advertisement",
  "social_media",
] as const;

const lengths = ["short", "medium", "long"] as const;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readString(
  value: unknown,
  keys: string[],
  depth = 0,
): string | null {
  if (depth > 4 || !isRecord(value)) return null;

  for (const key of keys) {
    const candidate = value[key];
    if (typeof candidate === "string" && candidate.trim()) {
      return candidate;
    }
  }

  for (const key of ["result", "data", "output", "response"]) {
    const nested = value[key];
    if (isRecord(nested)) {
      const found = readString(nested, keys, depth + 1);
      if (found) return found;
    }
  }

  return null;
}

function readSources(value: unknown, depth = 0): Source[] {
  if (depth > 4 || !isRecord(value)) return [];

  if (Array.isArray(value.sources)) {
    return value.sources.filter(isRecord).map((item) => ({
      id:
        typeof item.id === "string" || typeof item.id === "number"
          ? item.id
          : undefined,
      title: typeof item.title === "string" ? item.title : "Untitled source",
      url: typeof item.url === "string" ? item.url : undefined,
      characters:
        typeof item.characters === "number" ? item.characters : undefined,
    }));
  }

  for (const key of ["result", "data", "output", "response"]) {
    if (isRecord(value[key])) {
      const found = readSources(value[key], depth + 1);
      if (found.length) return found;
    }
  }

  return [];
}

function readCreativeMediaAsset(value: unknown): CreativeMediaAsset | null {
  if (!isRecord(value)) return null;

  const id = typeof value.id === "string" ? value.id : "";
  const fileUrl = typeof value.file_url === "string" ? value.file_url : "";
  if (!id || !fileUrl) return null;

  return {
    id,
    media_type: String(value.media_type).toLowerCase() === "video" ? "video" : "image",
    file_url: fileUrl,
    prompt: typeof value.prompt === "string" ? value.prompt : "",
    provider: typeof value.provider === "string" ? value.provider : "",
    model: typeof value.model === "string" ? value.model : "",
    mime_type: typeof value.mime_type === "string" ? value.mime_type : "image/jpeg",
    file_size: typeof value.file_size === "number" ? value.file_size : 0,
    width: typeof value.width === "number" ? value.width : null,
    height: typeof value.height === "number" ? value.height : null,
    duration: typeof value.duration === "number" ? value.duration : null,
    created_at: typeof value.created_at === "string"
      ? value.created_at
      : new Date().toISOString(),
  };
}

function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return "Something went wrong. Please try again.";
}

async function downloadCreativeDocument(fileUrl: string, filename: string) {
  type SaveHandle = {
    createWritable: () => Promise<{
      write: (data: Blob) => Promise<void>;
      close: () => Promise<void>;
    }>;
  };

  const pickerWindow = window as Window & {
    showSaveFilePicker?: (options: { suggestedName: string }) => Promise<SaveHandle>;
  };

  // Start the native save dialog synchronously within the user click.
  const savePromise = pickerWindow.showSaveFilePicker
    ? pickerWindow.showSaveFilePicker({ suggestedName: filename })
    : null;

  const blob = await apiBlob(fileUrl);
  if (!blob.size) throw new Error("The generated document is empty.");

  if (savePromise) {
    const handle = await savePromise;
    const writable = await handle.createWritable();
    await writable.write(blob);
    await writable.close();
    return;
  }

  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  window.setTimeout(() => {
    anchor.remove();
    URL.revokeObjectURL(objectUrl);
  }, 10000);
}

function createId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
}

export function CreativeStudioWorkspace() {
  const router = useRouter();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const conversationEndRef = useRef<HTMLDivElement>(null);

  const [authReady, setAuthReady] = useState(false);
  const [mode, setMode] = useState<StudioMode>("content");
  const [activeTool, setActiveTool] = useState<"image" | "document" | "pdf" | null>(null);
  const [prompt, setPrompt] = useState("");
  const [contentType, setContentType] =
    useState<(typeof contentTypes)[number]>("general");
  const [length, setLength] =
    useState<(typeof lengths)[number]>("medium");
  const [menuOpen, setMenuOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [messages, setMessages] = useState<StudioMessage[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  const [galleryItems, setGalleryItems] = useState<CreativeMediaAsset[]>([]);
  const [galleryTab, setGalleryTab] = useState<"image" | "video">("image");
  const [galleryLoading, setGalleryLoading] = useState(false);
  const [galleryError, setGalleryError] = useState("");
  const [galleryRefresh, setGalleryRefresh] = useState(0);
  const [mediaUrls, setMediaUrls] = useState<Record<string, string>>({});
  const [selectedMedia, setSelectedMedia] =
    useState<CreativeMediaAsset | null>(null);
  const [deletingAssetId, setDeletingAssetId] = useState<string | null>(null);

  useEffect(() => {
    if (!getAccessToken()) {
      router.replace("/login");
      return;
    }

    const timer = window.setTimeout(() => setAuthReady(true), 0);
    return () => window.clearTimeout(timer);
  }, [router]);

  useEffect(() => {
    if (!authReady) return;

    let active = true;
    const createdUrls: string[] = [];

    const loadGallery = async () => {
      setGalleryLoading(true);
      setGalleryError("");
      setMediaUrls({});

      try {
        const payload = await api<MediaListResponse>(
          "/tools/creative-media/?limit=200",
        );

        if (!active) return;

        const items = Array.isArray(payload.results)
          ? payload.results
          : [];

        setGalleryItems(items);

        const imageItems = items.filter(
          (item) => item.media_type === "image",
        );

        const loaded = await Promise.allSettled(
          imageItems.map(async (item) => {
            const blob = await apiBlob(item.file_url);
            const objectUrl = URL.createObjectURL(blob);

            createdUrls.push(objectUrl);

            return [item.id, objectUrl] as const;
          }),
        );

        if (!active) {
          createdUrls.forEach((url) => URL.revokeObjectURL(url));
          return;
        }

        const nextUrls: Record<string, string> = {};

        loaded.forEach((result) => {
          if (result.status === "fulfilled") {
            const [id, url] = result.value;
            nextUrls[id] = url;
          }
        });

        setMediaUrls(nextUrls);

        if (loaded.some((result) => result.status === "rejected")) {
          setGalleryError(
            "Some media previews could not be loaded. Try refreshing the library.",
          );
        }
      } catch (loadError) {
        if (active) {
          setGalleryError(errorMessage(loadError));
        }
      } finally {
        if (active) setGalleryLoading(false);
      }
    };

    void loadGallery();

    return () => {
      active = false;
      createdUrls.forEach((url) => URL.revokeObjectURL(url));
    };
  }, [authReady, galleryRefresh]);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 4500);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    conversationEndRef.current?.scrollIntoView({
      behavior: "smooth",
      block: "end",
    });
  }, [messages, busy]);

  const chooseAction = useCallback((action: MenuAction) => {
    setMenuOpen(false);

    if (!action.available) {
      setNotice(
        `${action.label} is not available yet. Its provider integration is pending.`,
      );
      return;
    }

    if (action.id === "image") {
      setActiveTool("image");
      setMode("content");
      setError("");
      setNotice("Image Generation selected. Describe the image you want to create.");
      window.setTimeout(() => textareaRef.current?.focus(), 80);
      return;
    }

    if (action.id === "document" || action.id === "pdf") {
      setActiveTool(action.id);
      setMode("content");
      setError("");
      setNotice(
        action.id === "document"
          ? "Document Creation selected. Describe the document you want to create."
          : "PDF Creator selected. Enter the text you want to convert into a PDF.",
      );
      window.setTimeout(() => textareaRef.current?.focus(), 80);
      return;
    }

    if (action.mode) {
      setActiveTool(null);
      setMode(action.mode);
      setError("");
      setNotice("Web Research mode selected.");
      window.setTimeout(() => textareaRef.current?.focus(), 80);
    }
  }, []);

  const handleFileChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    setSelectedFile(file);

    if (file) {
      setNotice(
        `${file.name} selected locally. File processing is not available yet.`,
      );
    }
  };

  const runStudio = async (voiceCommand?: {
    prompt: string;
    mode: "content" | "research";
    tool: "image" | "document" | "pdf" | null;
  }) => {
    const cleanPrompt = (voiceCommand?.prompt ?? prompt).trim();

    if (!cleanPrompt || busy) return;

    const requestMode = voiceCommand ? voiceCommand.mode : mode;
    const requestTool = voiceCommand ? voiceCommand.tool : activeTool;
    const requestFile = selectedFile;
    const isImageEdit = Boolean(
      requestFile && /^image\/(jpeg|png|webp)$/i.test(requestFile.type),
    );

    if (requestFile && !isImageEdit) {
      setError("Image Editing currently accepts JPEG, PNG, or WebP images.");
      return;
    }

    const userMessage: StudioMessage = {
      id: createId(),
      role: "user",
      content: isImageEdit
        ? `${cleanPrompt}\nImage: ${requestFile!.name}`
        : cleanPrompt,
      mode: requestMode,
      tool: requestTool === "image" || isImageEdit ? "image" : undefined,
      time: new Date().toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
      }),
    };

    setMessages((previous) => [...previous, userMessage]);
    setPrompt("");
    setBusy(true);
    setError("");

    try {
      let response: ToolResponse;

      if (isImageEdit && requestFile) {
        const formData = new FormData();
        formData.append("image", requestFile);
        formData.append("prompt", cleanPrompt);

        const editResponse = await api<unknown>(
          "/tools/creative-media/edit/",
          { method: "POST", body: formData },
        );

        if (!isRecord(editResponse) || editResponse.status !== "success") {
          throw new Error(
            isRecord(editResponse) && typeof editResponse.detail === "string"
              ? editResponse.detail
              : "Image editing could not be completed.",
          );
        }

        const original = readCreativeMediaAsset(editResponse.original);
        const edited = readCreativeMediaAsset(editResponse.edited);

        if (!original || !edited) {
          throw new Error("The image editing service returned invalid media assets.");
        }

        const previewResults = await Promise.allSettled([
          apiBlob(original.file_url),
          apiBlob(edited.file_url),
        ]);

        const nextUrls: Record<string, string> = {};
        previewResults.forEach((result, index) => {
          if (result.status === "fulfilled") {
            const asset = index === 0 ? original : edited;
            nextUrls[asset.id] = URL.createObjectURL(result.value);
          }
        });

        if (Object.keys(nextUrls).length) {
          setMediaUrls((previous) => ({ ...previous, ...nextUrls }));
        }

        setGalleryItems((previous) => [
          edited,
          original,
          ...previous.filter(
            (item) => item.id !== original.id && item.id !== edited.id,
          ),
        ]);
        setGalleryTab("image");

        if (Object.keys(nextUrls).length !== 2) {
          setGalleryRefresh((previous) => previous + 1);
        }

        setMessages((previous) => [
          ...previous,
          {
            id: createId(),
            role: "assistant",
            content: "Your image has been edited. Both the original and edited images have been saved to your Media Library.",
            mode: requestMode,
            tool: "image",
            mediaAssetIds: [original.id, edited.id],
            time: new Date().toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
            }),
          },
        ]);

        setSelectedFile(null);
        if (fileInputRef.current) fileInputRef.current.value = "";
        setNotice("Image edited. Original and edited versions saved.");
        return;
      }

      if (requestTool === "image") {
        response = await api<ToolResponse>("/tools/execute/", {
          method: "POST",
          body: JSON.stringify({
            tool_name: "creative_studio.image.generate",
            input_data: {
              prompt: cleanPrompt,
              steps: 4,
            },
          }),
        });

        const status =
          typeof response.status === "string" ? response.status : "";

        if (
          status === "error" ||
          status === "denied" ||
          status === "requires_confirmation"
        ) {
          throw new Error(
            typeof response.message === "string"
              ? response.message
              : "Image generation could not be completed.",
          );
        }

        const outputData =
          response.output && typeof response.output === "object"
            ? response.output as Record<string, unknown>
            : {};

        const assetId =
          typeof outputData.asset_id === "string"
            ? outputData.asset_id
            : "";

        const fileUrl =
          typeof outputData.file_url === "string"
            ? outputData.file_url
            : "";

        if (!assetId || !fileUrl) {
          throw new Error(
            "The image service responded without a valid saved media asset.",
          );
        }

        const asset: CreativeMediaAsset = {
          id: assetId,
          media_type: "image",
          file_url: fileUrl,
          prompt: typeof outputData.prompt === "string"
            ? outputData.prompt
            : cleanPrompt,
          provider: typeof outputData.provider === "string"
            ? outputData.provider
            : "Cloud AI",
          model: typeof outputData.model === "string"
            ? outputData.model
            : "Image Generation",
          mime_type: typeof outputData.mime_type === "string"
            ? outputData.mime_type
            : "image/jpeg",
          file_size: typeof outputData.file_size === "number"
            ? outputData.file_size
            : 0,
          width: null,
          height: null,
          duration: null,
          created_at: new Date().toISOString(),
        };

        let previewLoaded = false;

        try {
          const blob = await apiBlob(fileUrl);
          const objectUrl = URL.createObjectURL(blob);

          setMediaUrls((previous) => ({
            ...previous,
            [assetId]: objectUrl,
          }));

          previewLoaded = true;
        } catch {
          // The generation is already saved. Gallery refresh can retry the preview.
        }

        setGalleryItems((previous) => [
          asset,
          ...previous.filter((item) => item.id !== assetId),
        ]);
        setGalleryTab("image");

        if (!previewLoaded) {
          setGalleryRefresh((previous) => previous + 1);
        }

        setMessages((previous) => [
          ...previous,
          {
            id: createId(),
            role: "assistant",
            content: previewLoaded
              ? "Your image has been generated and saved to your Media Library."
              : "Your image has been generated and saved. Its preview will be available in your Media Library.",
            mode: requestMode,
            tool: "image",
            mediaAssetId: assetId,
            time: new Date().toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
            }),
          },
        ]);

        setNotice("Image generated and saved to your Media Library.");
        return;
      }

      if (requestTool === "document" || requestTool === "pdf") {
        const isPdf = requestTool === "pdf";

        response = await api<ToolResponse>("/tools/execute/", {
          method: "POST",
          body: JSON.stringify({
            tool_name: isPdf
              ? "creative_studio.pdf.create"
              : "creative_studio.document.create",
            input_data: {
              prompt: cleanPrompt,
              tone: "professional",
              language: "same_as_prompt",
              length,
            },
          }),
        });

        const status =
          typeof response.status === "string" ? response.status : "";

        if (
          status === "error" ||
          status === "denied" ||
          status === "requires_confirmation"
        ) {
          throw new Error(
            typeof response.message === "string"
              ? response.message
              : "Document creation could not be completed.",
          );
        }

        const outputData = isRecord(response.output)
          ? response.output
          : {};

        const assetId =
          typeof outputData.asset_id === "string"
            ? outputData.asset_id
            : "";

        const fileUrl =
          typeof outputData.file_url === "string"
            ? outputData.file_url
            : "";

        const filename =
          typeof outputData.filename === "string"
            ? outputData.filename
            : isPdf
              ? "document.pdf"
              : "document.docx";

        if (!assetId || !fileUrl) {
          throw new Error(
            "The document service did not return a valid saved file.",
          );
        }

        setMessages((previous) => [
          ...previous,
          {
            id: createId(),
            role: "assistant",
            content: isPdf
              ? "Your PDF has been created and saved securely. Use the download button below to get your file."
              : "Your Word document has been generated and saved securely. Use the download button below to get your file.",
            mode: requestMode,
            tool: requestTool,
            documentFileUrl: fileUrl,
            documentFilename: filename,
            time: new Date().toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
            }),
          },
        ]);

        setNotice(
          isPdf
            ? "PDF created successfully."
            : "Word document created successfully.",
        );
        return;
      }

      if (requestMode === "research") {
        response = await api<ToolResponse>("/tools/execute/", {
          method: "POST",
          body: JSON.stringify({
            tool_name: "creative_studio.research",
            input_data: {
              query: cleanPrompt,
              max_sources: 5,
              language: "Persian",
            },
          }),
        });
      } else {
        response = await api<ToolResponse>("/tools/execute/", {
          method: "POST",
          body: JSON.stringify({
            tool_name: "content.generate",
            input_data: {
              prompt: cleanPrompt,
              content_type: contentType,
              tone: "professional",
              language: "same_as_prompt",
              audience: "general audience",
              keywords: [],
              length,
            },
          }),
        });
      }

      const status =
        typeof response.status === "string" ? response.status : "";

      if (
        status === "error" ||
        status === "denied" ||
        status === "requires_confirmation"
      ) {
        throw new Error(
          typeof response.message === "string"
            ? response.message
            : "The tool could not complete this request.",
        );
      }

      const output = readString(
        response,
        requestMode === "research"
          ? ["report", "content", "text", "answer"]
          : ["content", "text", "answer", "generated_text"],
      );

      if (!output) {
        throw new Error(
          "The service responded, but no readable result was returned.",
        );
      }

      const nextSources =
        requestMode === "research" ? readSources(response) : [];

      const assistantMessage: StudioMessage = {
        id: createId(),
        role: "assistant",
        content: output,
        mode: requestMode,
        time: new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
        }),
        sources: nextSources,
      };

      setMessages((previous) => [...previous, assistantMessage]);
      announceVoiceResponse(output.slice(0, 1200));
    } catch (requestError) {
      const message = errorMessage(requestError);
      announceVoiceResponse(`????? ??????? ?? ?????? ??????? ?????? ???: ${message}`);

      setMessages((previous) => [
        ...previous,
        {
          id: createId(),
          role: "assistant",
          content: message,
          mode: requestMode,
          time: new Date().toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit",
          }),
          failed: true,
        },
      ]);
    } finally {
      setBusy(false);
      window.setTimeout(() => textareaRef.current?.focus(), 50);
    }
  };
  useEffect(() => {
    if (!authReady || busy) return;

    const command = consumeVoiceAgentCommand("creative-studio");
    if (!command) return;

    void runStudio({
      prompt: command.prompt,
      mode: command.mode ?? "content",
      tool: command.tool ?? null,
    });
  }, [authReady]);

  const deleteMedia = async (asset: CreativeMediaAsset) => {
    const confirmed = window.confirm(
      "Delete this media permanently? This cannot be undone.",
    );

    if (!confirmed || deletingAssetId) return;

    setDeletingAssetId(asset.id);
    setGalleryError("");

    try {
      await api(
        `/tools/creative-media/${asset.id}/`,
        { method: "DELETE" },
      );

      const objectUrl = mediaUrls[asset.id];

      if (objectUrl) URL.revokeObjectURL(objectUrl);

      setMediaUrls((previous) => {
        const next = { ...previous };
        delete next[asset.id];
        return next;
      });

      setGalleryItems((previous) =>
        previous.filter((item) => item.id !== asset.id),
      );

      setSelectedMedia((previous) =>
        previous?.id === asset.id ? null : previous,
      );

      setNotice("Media deleted successfully.");
    } catch (deleteError) {
      setGalleryError(errorMessage(deleteError));
    } finally {
      setDeletingAssetId(null);
    }
  };

  const copyResult = async (value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setNotice("Copied to clipboard.");
    } catch {
      setNotice("Clipboard access is unavailable in this browser.");
    }
  };

  const startNewConversation = () => {
    if (busy) return;
    setMessages([]);
    setPrompt("");
    setError("");
    setMode("content");
    setActiveTool(null);
    setNotice("New conversation started.");
    textareaRef.current?.focus();
  };

  if (!authReady) {
    return (
      <main className={styles.loadingScreen}>
        <div className={styles.loaderOrb}>
          <Sparkles size={24} />
        </div>
        <span>Preparing Creative Studio...</span>
      </main>
    );
  }

  return (
    <main className={styles.root}>
      <div className={styles.ambientOne} />
      <div className={styles.ambientTwo} />
      <div className={styles.noiseLayer} />

      <header className={styles.topbar}>
        <div className={styles.brandGroup}>
          <Link
            href="/agents"
            className={styles.backButton}
            aria-label="Back to agents"
          >
            <ArrowLeft size={17} />
          </Link>

          <div className={styles.brandMark}>
            <WandSparkles size={20} />
          </div>

          <div>
            <div className={styles.brandName}>
              OMNI<span>AI</span>
            </div>
            <div className={styles.brandCaption}>CREATIVE STUDIO</div>
          </div>
        </div>

        <div className={styles.topbarRight}>
          <div className={styles.cloudBadge}>
            <span className={styles.statusDot} />
            CLOUD AI
          </div>

          <button
            type="button"
            className={styles.newChatButton}
            onClick={startNewConversation}
            disabled={busy}
          >
            <Plus size={15} />
            <span>New conversation</span>
          </button>

          <Link href="/agents" className={styles.exitLink}>
            All agents
          </Link>
        </div>
      </header>

      <section className={styles.studioLayout}>
        <div className={styles.conversationHeader}>
          <div>
            <div className={styles.eyebrow}>
              <span />
              YOUR CREATIVE WORKSPACE
            </div>
            <h1>
              Creative <span>Studio</span>
            </h1>
            <p>
              Research, write, explore and shape your next idea.
            </p>
          </div>

          <div className={styles.sessionIndicator}>
            <span />
            PRIVATE SESSION
          </div>
        </div>

        <section className={styles.galleryPanel} aria-label="Media library">
          <div className={styles.galleryHeader}>
            <div className={styles.galleryHeading}>
              <div className={styles.galleryHeadingIcon}>
                <ImageIcon size={17} />
              </div>
              <div>
                <h2>Media Library</h2>
                <p>Your generated media, saved privately</p>
              </div>
            </div>

            <button
              type="button"
              className={styles.galleryRefresh}
              onClick={() => setGalleryRefresh((value) => value + 1)}
              disabled={galleryLoading}
              aria-label="Refresh media library"
            >
              <RefreshCw
                size={15}
                className={galleryLoading ? styles.spin : ""}
              />
              <span>Refresh</span>
            </button>
          </div>

          <div className={styles.galleryToolbar}>
            <div className={styles.galleryTabs}>
              <button
                type="button"
                className={galleryTab === "image" ? styles.galleryTabActive : ""}
                onClick={() => setGalleryTab("image")}
              >
                <ImageIcon size={14} />
                Images
                <span>
                  {galleryItems.filter((item) => item.media_type === "image").length}
                </span>
              </button>

              <button
                type="button"
                className={galleryTab === "video" ? styles.galleryTabActive : ""}
                onClick={() => setGalleryTab("video")}
              >
                <Video size={14} />
                Videos
                <span>
                  {galleryItems.filter((item) => item.media_type === "video").length}
                </span>
              </button>
            </div>

            <span className={styles.galleryPrivacy}>
              <span />
              PRIVATE LIBRARY
            </span>
          </div>

          {galleryError && (
            <div className={styles.galleryError} role="alert">
              <CircleAlert size={15} />
              <span>{galleryError}</span>
              <button
                type="button"
                onClick={() => setGalleryError("")}
                aria-label="Dismiss gallery error"
              >
                <X size={14} />
              </button>
            </div>
          )}

          {galleryLoading ? (
            <div className={styles.galleryState}>
              <Loader2 size={21} className={styles.spin} />
              <span>Loading your media library...</span>
            </div>
          ) : (
            (() => {
              const visibleItems = galleryItems.filter(
                (item) => item.media_type === galleryTab,
              );

              if (visibleItems.length === 0) {
                return (
                  <div className={styles.galleryState}>
                    <div className={styles.galleryEmptyIcon}>
                      {galleryTab === "image" ? (
                        <ImageIcon size={22} />
                      ) : (
                        <Video size={22} />
                      )}
                    </div>
                    <strong>
                      {galleryTab === "image"
                        ? "No images yet"
                        : "No videos yet"}
                    </strong>
                    <span>
                      {galleryTab === "image"
                        ? "Images you generate will appear here."
                        : "Video generation is not connected yet."}
                    </span>
                  </div>
                );
              }

              return (
                <div className={styles.galleryGrid}>
                  {visibleItems.map((asset) => (
                    <article className={styles.galleryCard} key={asset.id}>
                      <button
                        type="button"
                        className={styles.galleryPreview}
                        onClick={() => {
                          if (asset.media_type === "image" && mediaUrls[asset.id]) {
                            setSelectedMedia(asset);
                          }
                        }}
                        disabled={
                          asset.media_type === "image" && !mediaUrls[asset.id]
                        }
                        aria-label={`Open ${asset.prompt || "generated media"}`}
                      >
                        {asset.media_type === "image" && mediaUrls[asset.id] ? (
                          <img
                            src={mediaUrls[asset.id]}
                            alt={asset.prompt || "Generated image"}
                          />
                        ) : (
                          <div className={styles.galleryPreviewPlaceholder}>
                            {asset.media_type === "video" ? (
                              <Video size={25} />
                            ) : (
                              <Loader2 size={20} className={styles.spin} />
                            )}
                          </div>
                        )}
                      </button>

                      <div className={styles.galleryCardInfo}>
                        <p title={asset.prompt}>
                          {asset.prompt || "Untitled generation"}
                        </p>

                        <div className={styles.galleryCardMeta}>
                          <span>
                            {asset.width && asset.height
                              ? `${asset.width} Ã— ${asset.height}`
                              : asset.media_type}
                          </span>
                          <span>
                            {new Date(asset.created_at).toLocaleDateString()}
                          </span>
                        </div>

                        <div className={styles.galleryCardActions}>
                          <span>{asset.provider || "Cloud provider"}</span>
                          <button
                            type="button"
                            onClick={() => void deleteMedia(asset)}
                            disabled={deletingAssetId === asset.id}
                            aria-label="Delete media"
                            title="Delete media"
                          >
                            {deletingAssetId === asset.id ? (
                              <Loader2 size={14} className={styles.spin} />
                            ) : (
                              <Trash2 size={14} />
                            )}
                          </button>
                        </div>
                      </div>
                    </article>
                  ))}
                </div>
              );
            })()
          )}

          <AnimatePresence>
            {selectedMedia && mediaUrls[selectedMedia.id] && (
              <motion.div
                className={styles.mediaLightbox}
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                onClick={() => setSelectedMedia(null)}
                role="presentation"
              >
                <motion.div
                  className={styles.mediaLightboxContent}
                  initial={{ opacity: 0, scale: 0.96, y: 10 }}
                  animate={{ opacity: 1, scale: 1, y: 0 }}
                  exit={{ opacity: 0, scale: 0.97 }}
                  onClick={(event) => event.stopPropagation()}
                  role="dialog"
                  aria-modal="true"
                  aria-label="Media preview"
                >
                  <div className={styles.mediaLightboxHeader}>
                    <div>
                      <strong>Image Preview</strong>
                      <span>
                        {selectedMedia.width && selectedMedia.height
                          ? `${selectedMedia.width} Ã— ${selectedMedia.height}`
                          : selectedMedia.mime_type}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => setSelectedMedia(null)}
                      aria-label="Close preview"
                    >
                      <X size={19} />
                    </button>
                  </div>

                  <img
                    src={mediaUrls[selectedMedia.id]}
                    alt={selectedMedia.prompt || "Generated image"}
                  />

                  <div className={styles.mediaLightboxPrompt}>
                    {selectedMedia.prompt || "No prompt recorded"}
                  </div>
                </motion.div>
              </motion.div>
            )}
          </AnimatePresence>
        </section>

        <section
          className={`${styles.conversation} ${
            messages.length === 0 ? styles.conversationEmpty : ""
          }`}
          aria-live="polite"
        >
          {messages.length === 0 ? (
            <motion.div
              className={styles.welcome}
              initial={{ opacity: 0, y: 18 }}
              animate={{ opacity: 1, y: 0 }}
            >
              <div className={styles.welcomeArtwork}>
                <div className={styles.welcomeOrbitOne} />
                <div className={styles.welcomeOrbitTwo} />
                <div className={styles.welcomeCore}>
                  <WandSparkles size={30} />
                </div>
                <span className={styles.welcomeStarOne}>âœ¦</span>
                <span className={styles.welcomeStarTwo}>âœ§</span>
              </div>

              <span className={styles.welcomeEyebrow}>
                A SPACE FOR YOUR IDEAS
              </span>
              <h2>
                What shall we
                <br />
                <span>create today?</span>
              </h2>
              <p>
                Start with a thought, a question, or a challenge.
                Your creative workspace is ready.
              </p>

              <div className={styles.suggestionGrid}>
                <button
                  type="button"
                  onClick={() => {
                    setMode("content");
                    setActiveTool(null);
                    setPrompt("Write a compelling article about ");
                    textareaRef.current?.focus();
                  }}
                >
                  <MessageSquareText size={17} />
                  <span>
                    <strong>Write something</strong>
                    <small>Articles, stories and ideas</small>
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setMode("research");
                    setPrompt("Research and explain ");
                    textareaRef.current?.focus();
                  }}
                >
                  <Globe2 size={17} />
                  <span>
                    <strong>Explore a topic</strong>
                    <small>Research with sources</small>
                  </span>
                </button>
              </div>
            </motion.div>
          ) : (
            <div className={styles.messageList}>
              {messages.map((message) => (
                <motion.article
                  key={message.id}
                  className={`${styles.message} ${
                    message.role === "user"
                      ? styles.userMessage
                      : styles.assistantMessage
                  }`}
                  initial={{ opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.22 }}
                >
                  <div className={styles.messageAvatar}>
                    {message.role === "user" ? (
                      <span>YOU</span>
                    ) : (
                      <WandSparkles size={17} />
                    )}
                  </div>

                  <div className={styles.messageContent}>
                    <div className={styles.messageMeta}>
                      <strong>
                        {message.role === "user" ? "You" : "OmniAI"}
                      </strong>
                      <span>{message.time}</span>
                      <span className={styles.messageMode}>
                        {message.tool === "image"
                          ? "IMAGE"
                          : message.tool === "document"
                            ? "DOCX"
                            : message.tool === "pdf"
                              ? "PDF"
                              : message.mode === "research"
                                ? "RESEARCH"
                                : "CONTENT"}
                      </span>
                    </div>

                    <div
                      className={`${styles.messageBubble} ${
                        message.failed ? styles.failedBubble : ""
                      }`}
                    >
                      {message.failed && (
                        <CircleAlert size={16} className={styles.failedIcon} />
                      )}
                      <div className={styles.messageText}>
                        {message.content}
                      </div>

                      {(message.mediaAssetIds ??
                        (message.mediaAssetId ? [message.mediaAssetId] : [])
                      ).map((assetId, index) => {
                        const previewUrl = mediaUrls[assetId];
                        if (!previewUrl) return null;

                        const asset = galleryItems.find(
                          (item) => item.id === assetId,
                        );

                        return (
                          <div key={assetId} className={styles.generatedImageGroup}>
                            <span className={styles.generatedImageLabel}>
                              {message.mediaAssetIds
                                ? index === 0 ? "Original image" : "Edited image"
                                : "Generated image"}
                            </span>
                            <button
                              type="button"
                              className={styles.generatedImageButton}
                              onClick={() => {
                                if (asset) setSelectedMedia(asset);
                              }}
                              aria-label={`Open ${index === 0 ? "original" : "edited"} image`}
                            >
                              <img
                                src={previewUrl}
                                alt={message.mediaAssetIds
                                  ? index === 0 ? "Original image" : "Edited image"
                                  : "AI-generated image"}
                                className={styles.generatedImage}
                              />
                            </button>
                          </div>
                        );
                      })}

                      {!message.failed && message.role === "assistant" && (
                        <div className={styles.messageActions}>
                          <button
                            type="button"
                            onClick={() => void copyResult(message.content)}
                          >
                            <Copy size={13} />
                            Copy
                          </button>
                          {message.documentFileUrl && message.documentFilename && (
                            <button
                              type="button"
                              onClick={() => {
                                void downloadCreativeDocument(
                                  message.documentFileUrl!,
                                  message.documentFilename!,
                                ).catch((downloadError) => {
                                  window.alert(errorMessage(downloadError));
                                });
                              }}
                            >
                              <Download size={13} />
                              Download {message.tool === "pdf" ? "PDF" : "DOCX"}
                            </button>
                          )}
                          <span>
                            <CheckCheck size={13} />
                            Response received
                          </span>
                        </div>
                      )}
                    </div>

                    {message.sources && message.sources.length > 0 && (
                      <div className={styles.sourcesCard}>
                        <div className={styles.sourcesTitle}>
                          <BookOpen size={15} />
                          <strong>Research sources</strong>
                          <span>{message.sources.length}</span>
                        </div>

                        {message.sources.map((source, index) => (
                          <div
                            className={styles.sourceItem}
                            key={source.id ?? `${message.id}-${index}`}
                          >
                            <span className={styles.sourceIndex}>
                              {String(index + 1).padStart(2, "0")}
                            </span>
                            <div>
                              <strong>
                                {source.title ?? "Untitled source"}
                              </strong>
                              {source.url && (
                                <a
                                  href={source.url}
                                  target="_blank"
                                  rel="noreferrer"
                                >
                                  Open source
                                  <ExternalLink size={11} />
                                </a>
                              )}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </motion.article>
              ))}

              <AnimatePresence>
                {busy && (
                  <motion.div
                    className={styles.typingRow}
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0 }}
                  >
                    <div className={styles.typingAvatar}>
                      <Sparkles size={16} />
                    </div>
                    <div className={styles.typingBubble}>
                      <div className={styles.typingDots}>
                        <span />
                        <span />
                        <span />
                      </div>
                      <span>
                        {selectedFile?.type.startsWith("image/")
                          ? "Editing your image..."
                          : activeTool === "image"
                            ? "Generating your image..."
                            : activeTool === "document"
                              ? "Creating your Word document..."
                              : activeTool === "pdf"
                                ? "Creating your PDF..."
                                : mode === "research"
                                  ? "Exploring sources..."
                                  : "Creating your response..."}
                      </span>
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>

              <div ref={conversationEndRef} />
            </div>
          )}
        </section>

        <div className={styles.composerDock}>
          <div className={styles.composerCard}>
            <div className={styles.composerTop}>
              <div className={styles.modeLabel}>
                <span className={styles.modeIcon}>
                  {activeTool === "image" ? (
                    <ImageIcon size={17} />
                  ) : mode === "research" ? (
                    <Globe2 size={17} />
                  ) : (
                    <MessageSquareText size={17} />
                  )}
                </span>
                <div>
                  <strong>
                    {activeTool === "image"
                      ? "Image Generation"
                      : mode === "research"
                        ? "Web Research"
                        : "Creative Assistant"}
                  </strong>
                  <span>
                    {activeTool === "image"
                      ? "Describe the image you want to generate"
                      : mode === "research"
                        ? "Source-backed research and analysis"
                        : "Your ideas, shaped with cloud AI"}
                  </span>
                </div>
              </div>

              <div className={styles.modeBadge}>
                <span />
                {activeTool === "image"
                  ? "IMAGE"
                  : mode === "research"
                    ? "RESEARCH"
                    : "CONTENT"}
              </div>
            </div>

            <textarea
              ref={textareaRef}
              className={styles.promptInput}
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              onKeyDown={(event) => {
                if (
                  event.key === "Enter" &&
                  (event.ctrlKey || event.metaKey) &&
                  !busy
                ) {
                  event.preventDefault();
                  void runStudio();
                }
              }}
              placeholder={
                selectedFile?.type.startsWith("image/")
                  ? "Describe how you want to edit this image..."
                  : activeTool === "image"
                    ? "Describe your image in detail..."
                    : mode === "research"
                    ? "Ask a question or describe a topic you want to investigate..."
                    : "Message Creative Studio. What would you like to create?"
              }
              maxLength={15000}
              disabled={busy}
              rows={3}
            />

            <div className={styles.composerBottom}>
              <div className={styles.composerTools}>
                <div className={styles.menuAnchor}>
                  <motion.button
                    type="button"
                    className={`${styles.plusButton} ${
                      menuOpen ? styles.plusActive : ""
                    }`}
                    onClick={() => setMenuOpen((value) => !value)}
                    whileTap={{ scale: 0.9 }}
                    aria-label="Open creative tools"
                    aria-expanded={menuOpen}
                  >
                    <motion.span
                      animate={{ rotate: menuOpen ? 45 : 0 }}
                      transition={{ duration: 0.22 }}
                    >
                      <Plus size={21} />
                    </motion.span>
                  </motion.button>

                  <AnimatePresence>
                    {menuOpen && (
                      <>
                        <motion.button
                          type="button"
                          className={styles.menuBackdrop}
                          aria-label="Close tools menu"
                          initial={{ opacity: 0 }}
                          animate={{ opacity: 1 }}
                          exit={{ opacity: 0 }}
                          onClick={() => setMenuOpen(false)}
                        />

                        <motion.div
                          className={styles.toolMenu}
                          initial={{ opacity: 0, y: 12, scale: 0.96 }}
                          animate={{ opacity: 1, y: 0, scale: 1 }}
                          exit={{ opacity: 0, y: 8, scale: 0.97 }}
                          transition={{ duration: 0.2 }}
                        >
                          <div className={styles.menuHeading}>
                            <span>CREATIVE TOOLS</span>
                            <button
                              type="button"
                              onClick={() => setMenuOpen(false)}
                              aria-label="Close menu"
                            >
                              <X size={15} />
                            </button>
                          </div>

                          <div className={styles.menuItems}>
                            {menuActions.map((action, index) => {
                              const Icon = action.icon;

                              return (
                                <motion.button
                                  type="button"
                                  key={action.id}
                                  className={styles.menuItem}
                                  onClick={() => chooseAction(action)}
                                  initial={{ opacity: 0, x: -8 }}
                                  animate={{ opacity: 1, x: 0 }}
                                  transition={{ delay: index * 0.04 }}
                                  whileHover={{ x: 3 }}
                                >
                                  <span className={styles.menuItemIcon}>
                                    <Icon size={17} />
                                  </span>
                                  <span className={styles.menuItemText}>
                                    <strong>{action.label}</strong>
                                    <small>{action.description}</small>
                                  </span>
                                  <span
                                    className={
                                      action.available
                                        ? styles.availableTag
                                        : styles.soonTag
                                    }
                                  >
                                    {action.available ? "READY" : "SOON"}
                                  </span>
                                </motion.button>
                              );
                            })}
                          </div>
                        </motion.div>
                      </>
                    )}
                  </AnimatePresence>
                </div>

                <span className={styles.toolDivider} />

                <button
                  type="button"
                  className={styles.uploadButton}
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Paperclip size={16} />
                  <span>Upload file</span>
                </button>

                <input
                  ref={fileInputRef}
                  type="file"
                  className={styles.hiddenInput}
                  onChange={handleFileChange}
                  accept=".pdf,.doc,.docx,.txt,.md,.csv,.png,.jpg,.jpeg,.webp"
                />
              </div>

              <div className={styles.composerRight}>
                {mode === "content" && (
                  <select
                    className={styles.compactSelect}
                    aria-label="Content type"
                    value={contentType}
                    onChange={(event) =>
                      setContentType(
                        event.target.value as typeof contentType,
                      )
                    }
                    disabled={busy}
                  >
                    {contentTypes.map((type) => (
                      <option key={type} value={type}>
                        {type.replaceAll("_", " ")}
                      </option>
                    ))}
                  </select>
                )}

                {mode === "content" && (
                  <select
                    className={styles.compactSelect}
                    aria-label="Content length"
                    value={length}
                    onChange={(event) =>
                      setLength(event.target.value as typeof length)
                    }
                    disabled={busy}
                  >
                    {lengths.map((item) => (
                      <option key={item} value={item}>
                        {item}
                      </option>
                    ))}
                  </select>
                )}

                <button
                  type="button"
                  className={styles.sendButton}
                  onClick={() => void runStudio()}
                  disabled={busy || !prompt.trim()}
                  aria-label="Send message"
                >
                  {busy ? (
                    <Loader2 size={17} className={styles.spin} />
                  ) : (
                    <ArrowUp size={19} />
                  )}
                </button>
              </div>
            </div>

            <AnimatePresence>
              {selectedFile && (
                <motion.div
                  className={styles.fileNotice}
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: "auto" }}
                  exit={{ opacity: 0, height: 0 }}
                >
                  <FilePlus2 size={15} />
                  <span>{selectedFile.name}</span>
                  <small>
                    {selectedFile.type.startsWith("image/")
                      ? "Ready for AI image editing"
                      : "Document processing is not available yet"}
                  </small>
                  <button
                    type="button"
                    aria-label="Remove selected file"
                    onClick={() => {
                      setSelectedFile(null);
                      if (fileInputRef.current) {
                        fileInputRef.current.value = "";
                      }
                    }}
                  >
                    <X size={14} />
                  </button>
                </motion.div>
              )}
            </AnimatePresence>
          </div>

          <div className={styles.composerHint}>
            <span>Cloud-powered AI Â· No local inference</span>
            <span>
              <kbd>Ctrl</kbd> + <kbd>Enter</kbd> to send
            </span>
          </div>

          <AnimatePresence>
            {notice && (
              <motion.div
                className={styles.toast}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: 8 }}
              >
                <CircleAlert size={14} />
                <span>{notice}</span>
                <button
                  type="button"
                  onClick={() => setNotice("")}
                  aria-label="Dismiss notification"
                >
                  <X size={14} />
                </button>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </section>

      <footer className={styles.footer}>
        <span>OMNIAI CREATIVE STUDIO</span>
        <span>
          MADE FOR IDEAS <Sparkles size={12} />
        </span>
      </footer>
    </main>
  );
}


