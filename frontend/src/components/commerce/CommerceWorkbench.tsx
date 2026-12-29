"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import {
  Download,
  Film,
  GitBranch,
  Globe,
  Image as ImageIcon,
  Layers,
  Loader2,
  Package,
  Plus,
  RefreshCw,
  Settings2,
  Sparkles,
  Trash2,
  Upload,
  Wand2,
} from "lucide-react";
import {
  commerceApi,
  resolveCommerceMediaUrl,
  type CommerceAsset,
  type CommerceJob,
  type CommercePresets,
  type CommerceSettings,
  type LineageGraph,
  type MarketplaceId,
  type ProductSKU,
  type ProviderId,
  type ProviderStatusResponse,
  type StoryboardShot,
} from "@/lib/commerceApi";
import { useSettingsStore } from "@/store/settingsStore";
import { toast } from "@/store/toastStore";
import LineagePanel from "./LineagePanel";
import ProvidersPanel from "./ProvidersPanel";

type SubTab = "skus" | "image" | "suite" | "video" | "lineage" | "providers";
type ImageAspectId = "auto" | "1:1" | "4:5" | "3:4" | "9:16" | "4:3" | "16:9" | "custom";
type StrengthPresetId = "faithful" | "balanced" | "creative";

const STRENGTH_PRESETS: { id: StrengthPresetId; params: string }[] = [
  { id: "faithful", params: "denoise 0.55 · shift 2.5" },
  { id: "balanced", params: "denoise 0.65 · shift 3.0" },
  { id: "creative", params: "denoise 0.72 · shift 3.0" },
];

const ASPECT_RATIO_PRESETS: Record<Exclude<ImageAspectId, "auto" | "custom">, { width: number; height: number }> = {
  "1:1": { width: 1280, height: 1280 },
  "4:5": { width: 1024, height: 1280 },
  "3:4": { width: 960, height: 1280 },
  "9:16": { width: 720, height: 1280 },
  "4:3": { width: 1280, height: 960 },
  "16:9": { width: 1280, height: 720 },
};

const ASPECT_RATIO_IDS: ImageAspectId[] = ["auto", "1:1", "4:5", "3:4", "9:16", "4:3", "16:9", "custom"];

function resolveAspectDims(
  aspect: ImageAspectId,
  customW: number,
  customH: number
): { width?: number; height?: number } {
  if (aspect === "auto") return {};
  if (aspect === "custom") {
    const w = Math.max(256, Math.min(3000, Math.round(Number(customW) || 1024)));
    const h = Math.max(256, Math.min(3000, Math.round(Number(customH) || 1024)));
    return { width: w, height: h };
  }
  return ASPECT_RATIO_PRESETS[aspect];
}

const JOB_BADGE_CLASSES: Record<CommerceJob["status"], string> = {
  queued: "bg-status-pending-bg border-status-pending-border text-status-pending-fg",
  running: "bg-status-processing-bg border-status-processing-border text-status-processing-fg",
  succeeded: "bg-status-completed-bg border-status-completed-border text-status-completed-fg",
  failed: "bg-status-failed-bg border-status-failed-border text-status-failed-fg",
  awaiting_config: "bg-status-pending-bg border-status-pending-border text-status-pending-fg",
};

export default function CommerceWorkbench() {
  const t = useTranslations("commerce");
  const tt = useTranslations("commerce.toasts");
  const locale = useSettingsStore((s) => s.locale);
  const setLocale = useSettingsStore((s) => s.setLocale);

  const [subTab, setSubTab] = useState<SubTab>("skus");
  const [loading, setLoading] = useState(true);
  const [presets, setPresets] = useState<CommercePresets | null>(null);
  const [skus, setSkus] = useState<ProductSKU[]>([]);
  const [selectedSkuId, setSelectedSkuId] = useState<string | null>(null);
  const [assets, setAssets] = useState<CommerceAsset[]>([]);
  const [jobs, setJobs] = useState<CommerceJob[]>([]);
  const [lineage, setLineage] = useState<LineageGraph | null>(null);
  const [providerStatus, setProviderStatus] = useState<ProviderStatusResponse | null>(null);
  const [settings, setSettings] = useState<CommerceSettings | null>(null);
  const [parentAssetId, setParentAssetId] = useState<string | null>(null);

  // Create SKU form
  const [newSkuTitle, setNewSkuTitle] = useState("");
  const [newSkuBrand, setNewSkuBrand] = useState("");
  const [newSkuCategory, setNewSkuCategory] = useState("consumer electronics");
  const [newSkuMarketplace, setNewSkuMarketplace] = useState<MarketplaceId>("amazon_us");
  const [newSkuLocale, setNewSkuLocale] = useState("en-US");
  const [newSkuFeatures, setNewSkuFeatures] = useState("Ergonomic design, USB-C fast charging, Premium matte finish");

  // Image Studio state
  const [imgSlot, setImgSlot] = useState("lifestyle");
  const [imgAspect, setImgAspect] = useState<ImageAspectId>("auto");
  const [imgCustomW, setImgCustomW] = useState(1024);
  const [imgCustomH, setImgCustomH] = useState(1280);
  const [imgPrompt, setImgPrompt] = useState("");
  const [imgProvider, setImgProvider] = useState<ProviderId>("newbi");
  const [imgModel, setImgModel] = useState("muse-image");
  const [imgStrength, setImgStrength] = useState<StrengthPresetId>("balanced");

  // Suite & Tools state
  const [selectedSuiteId, setSelectedSuiteId] = useState("amazon_us_listing_pack");
  const [suiteMainAspect, setSuiteMainAspect] = useState<ImageAspectId>("1:1");
  const [suiteMainCustomW, setSuiteMainCustomW] = useState(1280);
  const [suiteMainCustomH, setSuiteMainCustomH] = useState(1280);
  const [suiteSecondaryAspect, setSuiteSecondaryAspect] = useState<ImageAspectId>("4:5");
  const [suiteSecondaryCustomW, setSuiteSecondaryCustomW] = useState(1024);
  const [suiteSecondaryCustomH, setSuiteSecondaryCustomH] = useState(1280);
  const [selectedTool, setSelectedTool] = useState<"cutout" | "tryon" | "inpaint" | "upscale">("cutout");
  const [toolPrompt, setToolPrompt] = useState("");
  const [toolProvider, setToolProvider] = useState<ProviderId>("newbi");
  const [scaleFactor, setScaleFactor] = useState(2);

  // Video & Storyboard state
  const [videoPrompt, setVideoPrompt] = useState("");
  const [videoDuration, setVideoDuration] = useState(5);
  const [videoAspect, setVideoAspect] = useState("16:9");
  const [videoProvider, setVideoProvider] = useState<ProviderId>("newbi");
  const [videoModel, setVideoModel] = useState("doubao-seedance-2-0-fast-260128");
  const [storyboardStyle, setStoryboardStyle] = useState("lifestyle");
  const [storyboardShotCount, setStoryboardShotCount] = useState(4);
  const [storyboardShots, setStoryboardShots] = useState<StoryboardShot[]>([]);
  const [burnSubtitles, setBurnSubtitles] = useState(true);
  const [uploadingVideoRef, setUploadingVideoRef] = useState(false);
  const [uploadingShotIdx, setUploadingShotIdx] = useState<number | null>(null);
  const [shotUploadBusyIdx, setShotUploadBusyIdx] = useState<number | null>(null);
  const [deletingAssetId, setDeletingAssetId] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const videoRefInputRef = useRef<HTMLInputElement>(null);
  const shotRefInputRef = useRef<HTMLInputElement>(null);

  const selectedSku = useMemo(() => skus.find((s) => s.id === selectedSkuId) || null, [skus, selectedSkuId]);
  const currentMarketplace = useMemo(
    () => presets?.marketplaces.find((m) => m.id === (selectedSku?.marketplace || newSkuMarketplace)) || null,
    [presets, selectedSku, newSkuMarketplace]
  );
  const imageAssets = useMemo(() => assets.filter((a) => a.mime_type.startsWith("image/")), [assets]);
  const uploadedAssets = useMemo(() => imageAssets.filter((a) => a.provider === "upload"), [imageAssets]);
  const activeParentAsset = useMemo(
    () => imageAssets.find((a) => a.id === parentAssetId) || imageAssets.find((a) => a.id === selectedSku?.primary_asset_id) || null,
    [imageAssets, parentAssetId, selectedSku]
  );

  const loadSkuDetail = useCallback(async (skuId: string) => {
    const [assetsRes, jobsRes, lineageRes] = await Promise.all([
      commerceApi.listAssets(skuId),
      commerceApi.listJobs(skuId),
      commerceApi.getLineage(skuId),
    ]);
    setAssets(assetsRes.items);
    setJobs(jobsRes.items);
    setLineage(lineageRes);
  }, []);

  const refreshProviders = useCallback(async (probe: boolean) => {
    const st = await commerceApi.getProviderStatus(probe);
    setProviderStatus(st);
  }, []);

  const bootstrap = useCallback(async () => {
    setLoading(true);
    try {
      const [presetRes, skuRes, statusRes, settingsRes] = await Promise.all([
        commerceApi.getPresets(),
        commerceApi.listSkus(),
        commerceApi.getProviderStatus(false),
        commerceApi.getSettings(),
      ]);
      setPresets(presetRes);
      setSkus(skuRes.items);
      setProviderStatus(statusRes);
      setSettings(settingsRes);
      if (skuRes.items.length > 0) {
        const firstId = skuRes.items[0].id;
        setSelectedSkuId(firstId);
        setParentAssetId(skuRes.items[0].primary_asset_id);
        await loadSkuDetail(firstId);
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [loadSkuDetail, tt]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  // Poll active jobs automatically
  useEffect(() => {
    if (!selectedSkuId) return;
    const hasActive = jobs.some((j) => j.status === "queued" || j.status === "running");
    if (!hasActive) return;
    const timer = setInterval(() => {
      void loadSkuDetail(selectedSkuId);
    }, 2500);
    return () => clearInterval(timer);
  }, [jobs, selectedSkuId, loadSkuDetail]);

  const handleSelectSku = async (sku: ProductSKU) => {
    setSelectedSkuId(sku.id);
    setParentAssetId(sku.primary_asset_id);
    setStoryboardShots([]);
    const mp = presets?.marketplaces.find((m) => m.id === sku.marketplace);
    if (mp) {
      setImgSlot(mp.slots[1]?.id || mp.slots[0].id);
      setVideoAspect(mp.video_aspect_ratio);
    }
    await loadSkuDetail(sku.id);
  };

  const handleCreateSku = async () => {
    if (!newSkuTitle.trim()) {
      toast.error(tt("enterSkuTitle"));
      return;
    }
    try {
      const sku = await commerceApi.createSku({
        title: newSkuTitle.trim(),
        brand: newSkuBrand.trim(),
        category: newSkuCategory.trim(),
        marketplace: newSkuMarketplace,
        locale: newSkuLocale,
        key_features: newSkuFeatures.split(/[,，\n]/).map((x) => x.trim()).filter(Boolean),
      });
      setNewSkuTitle("");
      setNewSkuBrand("");
      const listRes = await commerceApi.listSkus();
      setSkus(listRes.items);
      await handleSelectSku(sku);
      toast.success(tt("skuCreated", { title: sku.title }));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("skuCreateFailed"));
    }
  };

  const handleDeleteSku = async (skuId: string) => {
    try {
      await commerceApi.deleteSku(skuId);
      const listRes = await commerceApi.listSkus();
      setSkus(listRes.items);
      if (selectedSkuId === skuId) {
        const next = listRes.items[0] || null;
        setSelectedSkuId(next?.id || null);
        setParentAssetId(next?.primary_asset_id || null);
        if (next) await loadSkuDetail(next.id);
        else {
          setAssets([]);
          setJobs([]);
          setLineage(null);
        }
      }
      toast.success(tt("skuDeleted"));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("deleteFailed"));
    }
  };

  const handleUpload = async (file: File | null, target: "sku" | "video" | number = "sku") => {
    if (!file || !selectedSkuId) return;
    if (target === "video") setUploadingVideoRef(true);
    if (typeof target === "number") setShotUploadBusyIdx(target);
    try {
      const asset = await commerceApi.uploadProductImage(selectedSkuId, file);
      if (typeof target === "number") {
        setStoryboardShots((prev) =>
          prev.map((shot, idx) => (idx === target ? { ...shot, source_asset_id: asset.id } : shot))
        );
      } else {
        setParentAssetId(asset.id);
      }
      const listRes = await commerceApi.listSkus();
      setSkus(listRes.items);
      await loadSkuDetail(selectedSkuId);
      toast.success(target === "sku" ? tt("uploaded") : tt("refUploaded"));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("uploadFailed"));
    } finally {
      if (target === "video") setUploadingVideoRef(false);
      if (typeof target === "number") {
        setUploadingShotIdx(null);
        setShotUploadBusyIdx(null);
      }
    }
  };

  const handleFormatWhiteBg = async () => {
    if (!selectedSkuId) return;
    try {
      await commerceApi.formatWhiteBg(selectedSkuId, parentAssetId, 2000);
      await loadSkuDetail(selectedSkuId);
      toast.success(tt("whiteBgDone"));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("whiteBgFailed"));
    }
  };

  const handleSubmitImageJob = async () => {
    if (!selectedSku) return;
    try {
      const slot = currentMarketplace?.slots.find((s) => s.id === imgSlot);
      const dims = resolveAspectDims(imgAspect, imgCustomW, imgCustomH);
      await commerceApi.createImageJob({
        sku_id: selectedSku.id,
        parent_asset_id: parentAssetId,
        kind: slot?.kind || "scene",
        marketplace: selectedSku.marketplace,
        slot: imgSlot,
        locale: selectedSku.locale,
        prompt: imgPrompt,
        provider: imgProvider,
        model: imgModel,
        ...dims,
        ...(imgProvider === "comfyui" ? { strength_preset: imgStrength } : {}),
      });
      await loadSkuDetail(selectedSku.id);
      toast.success(tt("imageQueued", { provider: imgProvider }));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("imageQueueFailed"));
    }
  };

  const handleSubmitSuiteJob = async () => {
    if (!selectedSku) return;
    try {
      const mainDims = resolveAspectDims(suiteMainAspect, suiteMainCustomW, suiteMainCustomH);
      const secondaryDims = resolveAspectDims(suiteSecondaryAspect, suiteSecondaryCustomW, suiteSecondaryCustomH);
      await commerceApi.createSuiteJob({
        sku_id: selectedSku.id,
        parent_asset_id: parentAssetId,
        suite_id: selectedSuiteId,
        marketplace: selectedSku.marketplace,
        locale: selectedSku.locale,
        provider: imgProvider,
        model: imgModel,
        main_width: mainDims.width,
        main_height: mainDims.height,
        secondary_width: secondaryDims.width,
        secondary_height: secondaryDims.height,
        ...(imgProvider === "comfyui" ? { strength_preset: imgStrength } : {}),
      });
      await loadSkuDetail(selectedSku.id);
      toast.success(tt("suiteQueued"));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("suiteQueueFailed"));
    }
  };

  const handleSubmitToolJob = async () => {
    if (!selectedSku) return;
    const sourceId = parentAssetId || selectedSku.primary_asset_id || assets.find((a) => a.mime_type.startsWith("image/"))?.id;
    if (!sourceId) {
      toast.error(tt("uploadFirst"));
      return;
    }
    try {
      const effectiveProvider: ProviderId = selectedTool === "upscale" && toolProvider === "local_pillow" ? "local_pillow" : toolProvider;
      await commerceApi.createToolJob({
        sku_id: selectedSku.id,
        parent_asset_id: sourceId,
        tool: selectedTool,
        prompt: toolPrompt,
        provider: effectiveProvider,
        model: imgModel,
        scale_factor: scaleFactor,
      });
      await loadSkuDetail(selectedSku.id);
      toast.success(tt("toolQueued", { tool: selectedTool, provider: effectiveProvider }));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("toolQueueFailed"));
    }
  };

  const handleSubmitVideoJob = async () => {
    if (!selectedSku) return;
    try {
      await commerceApi.createVideoJob({
        sku_id: selectedSku.id,
        parent_asset_id: parentAssetId,
        marketplace: selectedSku.marketplace,
        prompt: videoPrompt,
        duration_sec: videoDuration,
        aspect_ratio: videoAspect,
        provider: videoProvider,
        model: videoModel,
      });
      await loadSkuDetail(selectedSku.id);
      toast.success(
        videoProvider === "local_ffmpeg"
          ? tt("videoLocalQueued")
          : tt("videoQueued", { provider: videoProvider })
      );
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("videoQueueFailed"));
    }
  };

  const handlePlanStoryboard = async () => {
    if (!selectedSku) return;
    try {
      const res = await commerceApi.planStoryboard({
        sku_id: selectedSku.id,
        marketplace: selectedSku.marketplace,
        locale: selectedSku.locale,
        style: storyboardStyle,
        num_shots: storyboardShotCount,
      });
      setStoryboardShots(res.shots);
      toast.success(tt("storyboardPlanned", { count: res.shots.length }));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("storyboardPlanFailed"));
    }
  };

  const handleRenderStoryboard = async () => {
    if (!selectedSku || storyboardShots.length === 0) return;
    try {
      await commerceApi.renderStoryboard({
        sku_id: selectedSku.id,
        marketplace: selectedSku.marketplace,
        aspect_ratio: videoAspect,
        shots: storyboardShots,
        crossfade_sec: 0.4,
        burn_subtitles: burnSubtitles,
      });
      await loadSkuDetail(selectedSku.id);
      toast.success(tt("storyboardRenderQueued"));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("storyboardRenderFailed"));
    }
  };

  const handleDeleteAsset = async (assetId: string) => {
    if (!selectedSkuId || deletingAssetId === assetId) return;
    setDeletingAssetId(assetId);
    try {
      await commerceApi.deleteAsset(assetId);
      setParentAssetId((prev) => (prev === assetId ? null : prev));
      setStoryboardShots((prev) =>
        prev.map((shot) => (shot.source_asset_id === assetId ? { ...shot, source_asset_id: null } : shot))
      );
      const [listRes] = await Promise.all([commerceApi.listSkus(), loadSkuDetail(selectedSkuId)]);
      setSkus(listRes.items);
      toast.success(tt("assetDeleted"));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("deleteFailed"));
    } finally {
      setDeletingAssetId((prev) => (prev === assetId ? null : prev));
    }
  };

  const tabs: { id: SubTab; label: string; icon: typeof Package }[] = [
    { id: "skus", label: t("tabs.skus"), icon: Package },
    { id: "image", label: t("tabs.image"), icon: ImageIcon },
    { id: "suite", label: t("tabs.suite"), icon: Layers },
    { id: "video", label: t("tabs.video"), icon: Film },
    { id: "lineage", label: t("tabs.lineage"), icon: GitBranch },
    { id: "providers", label: t("tabs.providers"), icon: Settings2 },
  ];

  return (
    <div className="h-full overflow-y-auto px-5 py-6 md:px-8 space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-glass-border pb-4">
        <div>
          <div className="font-mono text-[0.6875rem] uppercase tracking-[0.18em] text-primary mb-1">
            {t("eyebrow")}
          </div>
          <h1 className="font-display atelier-display text-2xl md:text-3xl font-bold text-foreground">
            {t("title")}
          </h1>
          <p className="text-xs md:text-sm text-text-secondary mt-1">
            {t("subtitle")}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center rounded-lg border border-border bg-surface p-0.5 text-xs font-medium">
            <Globe size={13} className="mx-2 text-text-muted" />
            <button
              type="button"
              onClick={() => setLocale("zh")}
              className={`rounded-md px-2.5 py-1 transition-colors ${
                locale === "zh" ? "bg-primary text-on-accent font-semibold" : "text-text-secondary hover:text-foreground"
              }`}
            >
              中文
            </button>
            <button
              type="button"
              onClick={() => setLocale("en")}
              className={`rounded-md px-2.5 py-1 transition-colors ${
                locale === "en" ? "bg-primary text-on-accent font-semibold" : "text-text-secondary hover:text-foreground"
              }`}
            >
              EN
            </button>
          </div>
          {selectedSku && (
            <a
              href={commerceApi.exportZipUrl(selectedSku.id)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-foreground hover:bg-hover-bg"
            >
              <Download size={13} /> {t("exportZip")}
            </a>
          )}
          <button
            type="button"
            onClick={() => void bootstrap()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-foreground hover:bg-hover-bg"
          >
            <RefreshCw size={13} /> {t("refresh")}
          </button>
        </div>
      </div>

      {/* Sub-navigation */}
      <div className="flex flex-wrap gap-2">
        {tabs.map(({ id, label, icon: Icon }) => {
          const active = subTab === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => setSubTab(id)}
              className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-medium border transition-colors ${
                active
                  ? "border-primary bg-primary/15 text-foreground"
                  : "border-glass-border bg-surface/60 text-text-secondary hover:text-foreground hover:bg-hover-bg"
              }`}
            >
              <Icon size={14} className={active ? "text-primary" : ""} />
              {label}
            </button>
          );
        })}
      </div>

      {loading ? (
        <div className="flex items-center gap-2 text-sm text-text-secondary py-16 justify-center">
          <Loader2 size={18} className="animate-spin" /> {t("loading")}
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
          {/* Main Panel */}
          <div className={subTab === "providers" ? "xl:col-span-12 space-y-5" : "xl:col-span-8 space-y-5"}>
            {/* Active SKU selector bar (except providers tab) */}
            {subTab !== "providers" && subTab !== "skus" && (
              <div className="rounded-xl border border-glass-border bg-surface/70 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="text-xs font-medium text-text-secondary">{t("activeSku")}</span>
                  <select
                    value={selectedSkuId || ""}
                    onChange={(e) => {
                      const found = skus.find((s) => s.id === e.target.value);
                      if (found) void handleSelectSku(found);
                    }}
                    className="glass-input text-xs py-1.5"
                  >
                    {skus.length === 0 && <option value="">{t("createSkuFirst")}</option>}
                    {skus.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.title} ({s.marketplace} · {s.locale})
                      </option>
                    ))}
                  </select>
                </div>
                {parentAssetId && (
                  <span className="text-[0.6875rem] font-mono text-text-muted">
                    {t("branchParent", { id: parentAssetId })}
                  </span>
                )}
              </div>
            )}

            {/* SKUs Tab */}
            {subTab === "skus" && (
              <div className="space-y-5">
                <div className="rounded-xl border border-glass-border bg-surface/80 p-5 space-y-4">
                  <h2 className="text-sm font-semibold text-foreground inline-flex items-center gap-2">
                    <Plus size={15} className="text-primary" /> {t("skus.createHeading")}
                  </h2>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    <input
                      value={newSkuTitle}
                      onChange={(e) => setNewSkuTitle(e.target.value)}
                      placeholder={t("skus.titlePlaceholder")}
                      className="glass-input text-xs md:col-span-2"
                    />
                    <input
                      value={newSkuBrand}
                      onChange={(e) => setNewSkuBrand(e.target.value)}
                      placeholder={t("skus.brandPlaceholder")}
                      className="glass-input text-xs"
                    />
                    <select
                      value={newSkuMarketplace}
                      onChange={(e) => setNewSkuMarketplace(e.target.value as MarketplaceId)}
                      className="glass-input text-xs"
                    >
                      {presets?.marketplaces.map((m) => (
                        <option key={m.id} value={m.id}>{m.name}</option>
                      ))}
                    </select>
                    <select
                      value={newSkuLocale}
                      onChange={(e) => setNewSkuLocale(e.target.value)}
                      className="glass-input text-xs"
                    >
                      {presets?.locales.map((l) => (
                        <option key={l.code} value={l.code}>{l.label}</option>
                      ))}
                    </select>
                    <input
                      value={newSkuCategory}
                      onChange={(e) => setNewSkuCategory(e.target.value)}
                      placeholder={t("skus.categoryPlaceholder")}
                      className="glass-input text-xs"
                    />
                  </div>
                  <input
                    value={newSkuFeatures}
                    onChange={(e) => setNewSkuFeatures(e.target.value)}
                    placeholder={t("skus.featuresPlaceholder")}
                    className="glass-input w-full text-xs"
                  />
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={() => void handleCreateSku()}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-on-accent hover:bg-primary-hover transition-colors"
                    >
                      <Plus size={13} /> {t("skus.createBtn")}
                    </button>
                  </div>
                </div>

                {/* SKU list */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {skus.map((sku) => {
                    const isSelected = sku.id === selectedSkuId;
                    return (
                      <div
                        key={sku.id}
                        onClick={() => void handleSelectSku(sku)}
                        className={`cursor-pointer rounded-xl border p-4 space-y-3 transition-colors ${
                          isSelected
                            ? "border-primary bg-primary/10"
                            : "border-glass-border bg-surface/70 hover:bg-hover-bg"
                        }`}
                      >
                        <div className="flex items-start gap-3">
                          <div className="w-16 h-16 rounded-lg overflow-hidden bg-surface-inset flex-shrink-0 grid place-items-center">
                            {sku.cover_url ? (
                              <img src={resolveCommerceMediaUrl(sku.cover_url)} alt={sku.title} className="w-full h-full object-cover" />
                            ) : (
                              <Package size={20} className="text-text-muted" />
                            )}
                          </div>
                          <div className="flex-1 min-w-0">
                            <div className="text-sm font-semibold text-foreground truncate">{sku.title}</div>
                            <div className="text-[0.6875rem] font-mono text-text-muted mt-0.5">
                              {sku.marketplace} · {sku.locale} · {t("skus.assetsCount", { count: sku.asset_count || 0 })}
                            </div>
                            <div className="text-xs text-text-secondary mt-1 line-clamp-1">
                              {sku.key_features.join(" · ")}
                            </div>
                          </div>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              void handleDeleteSku(sku.id);
                            }}
                            className="p-1.5 rounded-md text-text-muted hover:text-status-failed-fg hover:bg-surface"
                            aria-label={t("skus.deleteAria")}
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Upload & free compliance action */}
                {selectedSku && (
                  <div className="rounded-xl border border-glass-border bg-surface/80 p-5 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <div className="text-sm font-semibold text-foreground">{t("skus.sourcePhotoTitle", { title: selectedSku.title })}</div>
                        <div className="text-xs text-text-secondary">{t("skus.sourcePhotoDesc")}</div>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <input
                          ref={fileInputRef}
                          type="file"
                          accept="image/png,image/jpeg,image/webp"
                          className="hidden"
                          onChange={(e) => {
                            const file = e.target.files?.[0] || null;
                            e.target.value = "";
                            void handleUpload(file);
                          }}
                        />
                        <button
                          type="button"
                          onClick={() => fileInputRef.current?.click()}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3.5 py-2 text-xs font-semibold text-on-accent hover:bg-primary-hover transition-colors"
                        >
                          <Upload size={13} /> {t("skus.uploadBtn")}
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleFormatWhiteBg()}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-elevated px-3.5 py-2 text-xs font-medium text-foreground hover:bg-hover-bg"
                        >
                          <Sparkles size={13} /> {t("skus.whiteBgBtn")}
                        </button>
                      </div>
                    </div>

                    {uploadedAssets.length > 0 && (
                      <div className="space-y-2 border-t border-border/70 pt-3">
                        <div className="text-[0.6875rem] font-mono text-text-muted">
                          {t("skus.uploadedListLabel", { count: uploadedAssets.length })}
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                          {uploadedAssets.map((asset) => {
                            const isSelected = activeParentAsset?.id === asset.id;
                            const isDeleting = deletingAssetId === asset.id;
                            return (
                              <div
                                key={asset.id}
                                onClick={() => setParentAssetId(asset.id)}
                                className={`flex items-center gap-2.5 rounded-lg border p-2 cursor-pointer bg-elevated transition-colors ${
                                  isSelected ? "border-primary ring-1 ring-primary" : "border-border hover:border-border-hover"
                                }`}
                              >
                                <img
                                  src={resolveCommerceMediaUrl(asset.file_url)}
                                  alt={asset.title || asset.kind}
                                  className="w-11 h-11 rounded-md object-cover bg-surface-inset flex-shrink-0"
                                />
                                <div className="flex-1 min-w-0">
                                  <div className="text-xs font-medium text-foreground truncate">{asset.title || asset.kind}</div>
                                  <div className="text-[0.625rem] font-mono text-text-muted">
                                    {asset.width && asset.height ? `${asset.width}×${asset.height}` : asset.provider}
                                  </div>
                                </div>
                                <button
                                  type="button"
                                  disabled={isDeleting}
                                  title={t("sidebar.deleteAssetAria")}
                                  aria-label={t("sidebar.deleteAssetAria")}
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    void handleDeleteAsset(asset.id);
                                  }}
                                  className="inline-flex items-center justify-center rounded-md border border-border bg-surface p-1.5 text-text-muted hover:text-status-failed-fg hover:border-status-failed-border hover:bg-status-failed-bg/40 disabled:opacity-50 flex-shrink-0 transition-colors"
                                >
                                  {isDeleting ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />}
                                </button>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* Image Studio Tab */}
            {subTab === "image" && (
              <div className="rounded-xl border border-glass-border bg-surface/80 p-5 space-y-4">
                <div>
                  <h2 className="text-sm font-semibold text-foreground">{t("image.heading")}</h2>
                  <p className="text-xs text-text-secondary mt-0.5">
                    {t.has(`image.slotGuides.${imgSlot}`)
                      ? t(`image.slotGuides.${imgSlot}`)
                      : currentMarketplace?.compliance_notes}
                  </p>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
                  <label className="space-y-1 text-xs">
                    <span className="text-text-secondary">{t("image.slotLabel")}</span>
                    <select value={imgSlot} onChange={(e) => setImgSlot(e.target.value)} className="glass-input w-full text-xs">
                      {currentMarketplace?.slots.map((s) => (
                        <option key={s.id} value={s.id}>{s.label} ({s.width}×{s.height})</option>
                      ))}
                    </select>
                  </label>
                  <label className="space-y-1 text-xs">
                    <span className="text-text-secondary">{t("aspect.label")}</span>
                    <select
                      value={imgAspect}
                      onChange={(e) => setImgAspect(e.target.value as ImageAspectId)}
                      className="glass-input w-full text-xs"
                    >
                      {ASPECT_RATIO_IDS.map((id) => (
                        <option key={id} value={id}>{t(`aspect.options.${id}`)}</option>
                      ))}
                    </select>
                  </label>
                  <label className="space-y-1 text-xs">
                    <span className="text-text-secondary">{t("image.providerLabel")}</span>
                    <select value={imgProvider} onChange={(e) => setImgProvider(e.target.value as ProviderId)} className="glass-input w-full text-xs">
                      <option value="newbi">{t("image.providerNewbi")}</option>
                      <option value="comfyui">{t("image.providerComfy")}</option>
                    </select>
                  </label>
                  <label className="space-y-1 text-xs">
                    <span className="text-text-secondary">{t("image.modelLabel")}</span>
                    {imgProvider === "comfyui" ? (
                      <div className="glass-input w-full text-xs font-mono text-text-secondary flex items-center h-[34px]">
                        {settings?.comfyui_workflows?.scene || settings?.comfyui_workflows?.scene_t2i
                          ? JSON.stringify(settings.comfyui_workflows.scene || settings.comfyui_workflows.scene_t2i).toLowerCase().includes("z_image_turbo")
                            ? "comfyui:z-image-turbo"
                            : "comfyui:scene"
                          : t("image.comfyModelUnset")}
                      </div>
                    ) : (
                      <input value={imgModel} onChange={(e) => setImgModel(e.target.value)} className="glass-input w-full text-xs font-mono" />
                    )}
                  </label>
                </div>
                {imgAspect === "custom" && (
                  <div className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-elevated px-3 py-2.5 text-xs">
                    <label className="inline-flex items-center gap-1.5">
                      <span className="text-text-secondary">{t("aspect.width")}</span>
                      <input
                        type="number"
                        min={256}
                        max={3000}
                        step={16}
                        value={imgCustomW}
                        onChange={(e) => setImgCustomW(Number(e.target.value) || 1024)}
                        className="glass-input w-24 text-xs font-mono py-1"
                      />
                    </label>
                    <span className="text-text-muted">×</span>
                    <label className="inline-flex items-center gap-1.5">
                      <span className="text-text-secondary">{t("aspect.height")}</span>
                      <input
                        type="number"
                        min={256}
                        max={3000}
                        step={16}
                        value={imgCustomH}
                        onChange={(e) => setImgCustomH(Number(e.target.value) || 1280)}
                        className="glass-input w-24 text-xs font-mono py-1"
                      />
                    </label>
                    <span className="text-[0.6875rem] text-text-muted">{t("aspect.customHint")}</span>
                  </div>
                )}
                {imgProvider === "comfyui" && (
                  <div className="space-y-1.5 rounded-lg border border-border bg-elevated px-3 py-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-medium text-foreground">{t("strength.label")}</span>
                      <span className="font-mono text-[0.6875rem] text-text-muted">
                        {STRENGTH_PRESETS.find((p) => p.id === imgStrength)?.params}
                      </span>
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      {STRENGTH_PRESETS.map((preset) => {
                        const active = imgStrength === preset.id;
                        return (
                          <button
                            key={preset.id}
                            type="button"
                            onClick={() => setImgStrength(preset.id)}
                            aria-pressed={active}
                            className={`rounded-md border px-2.5 py-2 text-left transition-colors ${
                              active
                                ? "border-primary bg-primary/15 text-foreground"
                                : "border-border bg-surface/60 text-text-secondary hover:text-foreground hover:bg-hover-bg"
                            }`}
                          >
                            <div className="text-xs font-semibold">{t(`strength.options.${preset.id}.label`)}</div>
                            <div className="text-[0.625rem] text-text-muted mt-0.5 leading-snug">
                              {t(`strength.options.${preset.id}.desc`)}
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
                <label className="block space-y-1 text-xs">
                  <span className="text-text-secondary">{t("image.promptLabel")}</span>
                  <textarea
                    rows={3}
                    value={imgPrompt}
                    onChange={(e) => setImgPrompt(e.target.value)}
                    placeholder={t("image.promptPlaceholder")}
                    className="glass-input w-full text-xs"
                  />
                </label>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[0.6875rem] text-text-muted">
                    {imgProvider === "newbi" ? t("image.paidHint") : t("image.comfyHint")}
                  </span>
                  <button
                    type="button"
                    disabled={!selectedSku}
                    onClick={() => void handleSubmitImageJob()}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-on-accent hover:bg-primary-hover disabled:opacity-50 transition-colors"
                  >
                    <Wand2 size={13} /> {t("image.generateBtn")}
                  </button>
                </div>
              </div>
            )}

            {/* Suite & Tools Tab */}
            {subTab === "suite" && (
              <div className="space-y-5">
                <div className="rounded-xl border border-glass-border bg-surface/80 p-5 space-y-4">
                  <h2 className="text-sm font-semibold text-foreground">{t("suite.heading")}</h2>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    {presets?.suites.map((suite) => (
                      <button
                        key={suite.id}
                        type="button"
                        onClick={() => setSelectedSuiteId(suite.id)}
                        className={`rounded-xl border p-3.5 text-left transition-colors ${
                          selectedSuiteId === suite.id
                            ? "border-primary bg-primary/10"
                            : "border-border bg-elevated hover:bg-hover-bg"
                        }`}
                      >
                        <div className="text-xs font-semibold text-foreground">{suite.name}</div>
                        <div className="text-[0.6875rem] text-text-secondary mt-1">{suite.description}</div>
                      </button>
                    ))}
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 rounded-lg border border-border bg-elevated p-3 text-xs">
                    <div className="space-y-1.5">
                      <label className="block space-y-1">
                        <span className="text-text-secondary">{t("aspect.mainLabel")}</span>
                        <select
                          value={suiteMainAspect}
                          onChange={(e) => setSuiteMainAspect(e.target.value as ImageAspectId)}
                          className="glass-input w-full text-xs"
                        >
                          {ASPECT_RATIO_IDS.map((id) => (
                            <option key={id} value={id}>{t(`aspect.options.${id}`)}</option>
                          ))}
                        </select>
                      </label>
                      {suiteMainAspect === "custom" && (
                        <div className="flex items-center gap-2">
                          <input
                            type="number"
                            min={256}
                            max={3000}
                            step={16}
                            value={suiteMainCustomW}
                            onChange={(e) => setSuiteMainCustomW(Number(e.target.value) || 1280)}
                            className="glass-input w-full text-xs font-mono py-1"
                            aria-label={t("aspect.width")}
                          />
                          <span className="text-text-muted">×</span>
                          <input
                            type="number"
                            min={256}
                            max={3000}
                            step={16}
                            value={suiteMainCustomH}
                            onChange={(e) => setSuiteMainCustomH(Number(e.target.value) || 1280)}
                            className="glass-input w-full text-xs font-mono py-1"
                            aria-label={t("aspect.height")}
                          />
                        </div>
                      )}
                    </div>
                    <div className="space-y-1.5">
                      <label className="block space-y-1">
                        <span className="text-text-secondary">{t("aspect.secondaryLabel")}</span>
                        <select
                          value={suiteSecondaryAspect}
                          onChange={(e) => setSuiteSecondaryAspect(e.target.value as ImageAspectId)}
                          className="glass-input w-full text-xs"
                        >
                          {ASPECT_RATIO_IDS.map((id) => (
                            <option key={id} value={id}>{t(`aspect.options.${id}`)}</option>
                          ))}
                        </select>
                      </label>
                      {suiteSecondaryAspect === "custom" && (
                        <div className="flex items-center gap-2">
                          <input
                            type="number"
                            min={256}
                            max={3000}
                            step={16}
                            value={suiteSecondaryCustomW}
                            onChange={(e) => setSuiteSecondaryCustomW(Number(e.target.value) || 1024)}
                            className="glass-input w-full text-xs font-mono py-1"
                            aria-label={t("aspect.width")}
                          />
                          <span className="text-text-muted">×</span>
                          <input
                            type="number"
                            min={256}
                            max={3000}
                            step={16}
                            value={suiteSecondaryCustomH}
                            onChange={(e) => setSuiteSecondaryCustomH(Number(e.target.value) || 1280)}
                            className="glass-input w-full text-xs font-mono py-1"
                            aria-label={t("aspect.height")}
                          />
                        </div>
                      )}
                    </div>
                  </div>
                  {imgProvider === "comfyui" && (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-elevated px-3 py-2 text-xs">
                      <span className="text-text-secondary">{t("strength.label")}</span>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {STRENGTH_PRESETS.map((preset) => {
                          const active = imgStrength === preset.id;
                          return (
                            <button
                              key={preset.id}
                              type="button"
                              onClick={() => setImgStrength(preset.id)}
                              aria-pressed={active}
                              className={`rounded-md border px-2.5 py-1 text-[0.6875rem] font-medium transition-colors ${
                                active
                                  ? "border-primary bg-primary/15 text-foreground"
                                  : "border-border bg-surface/60 text-text-secondary hover:text-foreground hover:bg-hover-bg"
                              }`}
                            >
                              {t(`strength.options.${preset.id}.label`)}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}
                  <div className="flex items-center justify-end gap-2">
                    <button
                      type="button"
                      disabled={!selectedSku}
                      onClick={() => void handleSubmitSuiteJob()}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-on-accent hover:bg-primary-hover disabled:opacity-50 transition-colors"
                    >
                      <Layers size={13} /> {t("suite.runBtn", { provider: imgProvider })}
                    </button>
                  </div>
                </div>

                <div className="rounded-xl border border-glass-border bg-surface/80 p-5 space-y-4">
                  <h2 className="text-sm font-semibold text-foreground">{t("suite.toolsHeading")}</h2>
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
                    {presets?.tools.map((tool) => (
                      <button
                        key={tool.id}
                        type="button"
                        onClick={() => {
                          setSelectedTool(tool.id);
                          setToolPrompt(tool.default_prompt);
                          if (tool.id === "upscale") setToolProvider("local_pillow");
                          else if (toolProvider === "local_pillow") setToolProvider("newbi");
                        }}
                        className={`rounded-lg border p-3 text-left transition-colors ${
                          selectedTool === tool.id
                            ? "border-primary bg-primary/10"
                            : "border-border bg-elevated hover:bg-hover-bg"
                        }`}
                      >
                        <div className="text-xs font-semibold text-foreground">{tool.name}</div>
                        <div className="text-[0.6875rem] text-text-muted mt-0.5 line-clamp-2">{tool.description}</div>
                      </button>
                    ))}
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    <select value={toolProvider} onChange={(e) => setToolProvider(e.target.value as ProviderId)} className="glass-input text-xs">
                      {selectedTool === "upscale" && <option value="local_pillow">{t("suite.localPillowOption")}</option>}
                      <option value="newbi">{t("suite.cloudOption")}</option>
                      <option value="comfyui">{t("suite.comfyOption")}</option>
                    </select>
                    {selectedTool === "upscale" && (
                      <select value={scaleFactor} onChange={(e) => setScaleFactor(Number(e.target.value))} className="glass-input text-xs">
                        <option value={2}>{t("suite.scaleOption", { factor: 2 })}</option>
                        <option value={3}>{t("suite.scaleOption", { factor: 3 })}</option>
                        <option value={4}>{t("suite.scaleOption", { factor: 4 })}</option>
                      </select>
                    )}
                  </div>
                  <textarea
                    rows={2}
                    value={toolPrompt}
                    onChange={(e) => setToolPrompt(e.target.value)}
                    placeholder={t("suite.promptPlaceholder")}
                    className="glass-input w-full text-xs"
                  />
                  <div className="flex justify-end">
                    <button
                      type="button"
                      disabled={!selectedSku}
                      onClick={() => void handleSubmitToolJob()}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-on-accent hover:bg-primary-hover disabled:opacity-50 transition-colors"
                    >
                      <Sparkles size={13} /> {t("suite.runToolBtn")}
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* Video & Storyboard Tab */}
            {subTab === "video" && (
              <div className="space-y-5">
                <div className="rounded-xl border border-glass-border bg-surface/80 p-5 space-y-4">
                  <h2 className="text-sm font-semibold text-foreground">{t("video.heading")}</h2>
                  {/* Start-frame / reference image selector & uploader */}
                  <div className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-elevated p-3">
                    <div className="w-16 h-16 rounded-lg overflow-hidden bg-surface-inset border border-border flex-shrink-0 grid place-items-center">
                      {activeParentAsset ? (
                        <img
                          src={resolveCommerceMediaUrl(activeParentAsset.file_url)}
                          alt={activeParentAsset.title || activeParentAsset.kind}
                          className="w-full h-full object-cover"
                        />
                      ) : (
                        <ImageIcon size={20} className="text-text-muted" />
                      )}
                    </div>
                    <div className="flex-1 min-w-[180px] space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-xs font-medium text-foreground">{t("video.refLabel")}</span>
                        {activeParentAsset?.width && activeParentAsset?.height && (
                          <span className="font-mono text-[0.6875rem] text-text-muted">
                            {activeParentAsset.width}×{activeParentAsset.height}
                          </span>
                        )}
                      </div>
                      <select
                        value={parentAssetId || ""}
                        onChange={(e) => setParentAssetId(e.target.value || null)}
                        disabled={!selectedSku}
                        className="glass-input w-full text-xs py-1.5"
                      >
                        <option value="">{t("video.refEmpty")}</option>
                        {imageAssets.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.title || a.kind} ({a.width && a.height ? `${a.width}×${a.height}` : a.provider})
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="flex items-center gap-2">
                      <input
                        ref={videoRefInputRef}
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        className="hidden"
                        onChange={(e) => {
                          const file = e.target.files?.[0] || null;
                          e.target.value = "";
                          void handleUpload(file, "video");
                        }}
                      />
                      <button
                        type="button"
                        disabled={!selectedSku || uploadingVideoRef}
                        onClick={() => videoRefInputRef.current?.click()}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-2 text-xs font-medium text-foreground hover:bg-hover-bg disabled:opacity-50 transition-colors"
                      >
                        {uploadingVideoRef ? <Loader2 size={13} className="animate-spin" /> : <Upload size={13} />}
                        {uploadingVideoRef ? t("video.uploadingRef") : t("video.uploadRefBtn")}
                      </button>
                      {parentAssetId && (
                        <button
                          type="button"
                          onClick={() => setParentAssetId(null)}
                          className="rounded-lg border border-border bg-surface px-2.5 py-2 text-xs text-text-secondary hover:text-foreground hover:bg-hover-bg transition-colors"
                        >
                          {t("video.clearRef")}
                        </button>
                      )}
                      {activeParentAsset && (
                        <button
                          type="button"
                          disabled={deletingAssetId === activeParentAsset.id}
                          title={t("sidebar.deleteAssetAria")}
                          aria-label={t("sidebar.deleteAssetAria")}
                          onClick={() => void handleDeleteAsset(activeParentAsset.id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-border bg-surface px-2.5 py-2 text-xs text-text-secondary hover:text-status-failed-fg hover:border-status-failed-border hover:bg-status-failed-bg/40 disabled:opacity-50 transition-colors"
                        >
                          {deletingAssetId === activeParentAsset.id ? (
                            <Loader2 size={13} className="animate-spin" />
                          ) : (
                            <Trash2 size={13} />
                          )}
                          {t("video.deleteRefBtn")}
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
                    <select value={videoProvider} onChange={(e) => setVideoProvider(e.target.value as ProviderId)} className="glass-input text-xs">
                      <option value="local_ffmpeg">{t("video.localFfmpegOption")}</option>
                      <option value="newbi">{t("video.newbiOption")}</option>
                      <option value="comfyui">{t("video.comfyOption")}</option>
                    </select>
                    <select value={videoAspect} onChange={(e) => setVideoAspect(e.target.value)} className="glass-input text-xs">
                      <option value="16:9">{t("video.aspect16x9")}</option>
                      <option value="9:16">{t("video.aspect9x16")}</option>
                      <option value="4:5">{t("video.aspect4x5")}</option>
                      <option value="1:1">{t("video.aspect1x1")}</option>
                    </select>
                    <select value={videoDuration} onChange={(e) => setVideoDuration(Number(e.target.value))} className="glass-input text-xs">
                      <option value={5}>{t("video.durationSec", { sec: 5 })}</option>
                      <option value={8}>{t("video.durationSec", { sec: 8 })}</option>
                      <option value={10}>{t("video.durationSec", { sec: 10 })}</option>
                    </select>
                    {videoProvider === "comfyui" ? (
                      <div className="glass-input text-xs font-mono text-text-secondary flex items-center">
                        {settings?.comfyui_workflows?.i2v
                          ? JSON.stringify(settings.comfyui_workflows.i2v).toLowerCase().includes("wan2.2")
                            ? "comfyui:wan2.2-i2v-4step"
                            : "comfyui:i2v"
                          : t("video.comfyModelUnset")}
                      </div>
                    ) : videoProvider === "local_ffmpeg" ? (
                      <div className="glass-input text-xs font-mono text-text-secondary flex items-center">
                        ffmpeg-kenburns
                      </div>
                    ) : (
                      <select value={videoModel} onChange={(e) => setVideoModel(e.target.value)} className="glass-input text-xs font-mono">
                        {(presets?.recommended_models.newbi_video || ["doubao-seedance-2-0-fast-260128"]).map((m) => (
                          <option key={m} value={m}>{m}</option>
                        ))}
                      </select>
                    )}
                  </div>
                  <textarea
                    rows={2}
                    value={videoPrompt}
                    onChange={(e) => setVideoPrompt(e.target.value)}
                    placeholder={t("video.promptPlaceholder")}
                    className="glass-input w-full text-xs"
                  />
                  <div className="flex justify-end">
                    <button
                      type="button"
                      disabled={!selectedSku}
                      onClick={() => void handleSubmitVideoJob()}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-on-accent hover:bg-primary-hover disabled:opacity-50 transition-colors"
                    >
                      <Film size={13} /> {t("video.generateBtn")}
                    </button>
                  </div>
                </div>

                {/* Storyboard Assembler */}
                <div className="rounded-xl border border-glass-border bg-surface/80 p-5 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h2 className="text-sm font-semibold text-foreground">{t("video.storyboardHeading")}</h2>
                      <p className="text-xs text-text-secondary">{t("video.storyboardDesc")}</p>
                    </div>
                    <div className="flex items-center gap-2">
                      <select value={storyboardStyle} onChange={(e) => setStoryboardStyle(e.target.value)} className="glass-input text-xs py-1.5">
                        <option value="lifestyle">{t("video.styleLifestyle")}</option>
                        <option value="cinematic">{t("video.styleCinematic")}</option>
                        <option value="minimal">{t("video.styleMinimal")}</option>
                        <option value="luxury">{t("video.styleLuxury")}</option>
                      </select>
                      <select value={storyboardShotCount} onChange={(e) => setStoryboardShotCount(Number(e.target.value))} className="glass-input text-xs py-1.5">
                        <option value={3}>{t("video.shotCount", { count: 3 })}</option>
                        <option value={4}>{t("video.shotCount", { count: 4 })}</option>
                        <option value={6}>{t("video.shotCount", { count: 6 })}</option>
                      </select>
                      <button
                        type="button"
                        disabled={!selectedSku}
                        onClick={() => void handlePlanStoryboard()}
                        className="rounded-lg border border-border bg-elevated px-3 py-1.5 text-xs font-medium text-foreground hover:bg-hover-bg"
                      >
                        {t("video.planBtn")}
                      </button>
                    </div>
                  </div>

                  <input
                    ref={shotRefInputRef}
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    className="hidden"
                    onChange={(e) => {
                      const file = e.target.files?.[0] || null;
                      e.target.value = "";
                      if (uploadingShotIdx !== null) {
                        void handleUpload(file, uploadingShotIdx);
                      }
                    }}
                  />
                  {storyboardShots.length > 0 && (
                    <div className="space-y-2.5">
                      {storyboardShots.map((shot, idx) => (
                        <div key={shot.index} className="rounded-lg border border-border bg-elevated p-3 grid grid-cols-1 md:grid-cols-12 gap-2 items-center text-xs">
                          <div className="md:col-span-2 font-mono text-primary font-semibold">
                            #{shot.index} {shot.shot_type}
                          </div>
                          <input
                            value={shot.subtitle_text}
                            onChange={(e) => {
                              const next = [...storyboardShots];
                              next[idx] = { ...shot, subtitle_text: e.target.value };
                              setStoryboardShots(next);
                            }}
                            className="glass-input text-xs md:col-span-4"
                            placeholder={t("video.subtitlePlaceholder")}
                          />
                          <div className="flex items-center gap-1.5 md:col-span-4">
                            <select
                              value={shot.source_asset_id || ""}
                              onChange={(e) => {
                                const next = [...storyboardShots];
                                next[idx] = { ...shot, source_asset_id: e.target.value || null };
                                setStoryboardShots(next);
                              }}
                              className="glass-input text-xs flex-1 min-w-0"
                            >
                              {assets.map((a) => (
                                <option key={a.id} value={a.id}>{a.title || a.kind}</option>
                              ))}
                            </select>
                            <button
                              type="button"
                              disabled={!selectedSku || shotUploadBusyIdx === idx}
                              title={t("video.uploadShotTitle")}
                              aria-label={t("video.uploadShotTitle")}
                              onClick={() => {
                                setUploadingShotIdx(idx);
                                shotRefInputRef.current?.click();
                              }}
                              className="inline-flex items-center justify-center rounded-md border border-border bg-surface p-2 text-text-secondary hover:text-foreground hover:bg-hover-bg disabled:opacity-50 flex-shrink-0 transition-colors"
                            >
                              {shotUploadBusyIdx === idx ? <Loader2 size={13} className="animate-spin" /> : <Upload size={13} />}
                            </button>
                          </div>
                          <input
                            type="number"
                            min={1}
                            max={10}
                            step={0.5}
                            value={shot.duration_sec}
                            onChange={(e) => {
                              const next = [...storyboardShots];
                              next[idx] = { ...shot, duration_sec: Number(e.target.value) || 3 };
                              setStoryboardShots(next);
                            }}
                            className="glass-input text-xs md:col-span-2"
                          />
                        </div>
                      ))}
                      <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
                        <label className="inline-flex items-center gap-2 text-xs text-text-secondary">
                          <input type="checkbox" checked={burnSubtitles} onChange={(e) => setBurnSubtitles(e.target.checked)} />
                          {t("video.burnSubtitles")}
                        </label>
                        <button
                          type="button"
                          onClick={() => void handleRenderStoryboard()}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-on-accent hover:bg-primary-hover transition-colors"
                        >
                          <Film size={13} /> {t("video.assembleBtn")}
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Lineage Tab */}
            {subTab === "lineage" && (
              <LineagePanel
                lineage={lineage}
                onBranchFromAsset={(assetId) => {
                  setParentAssetId(assetId);
                  setSubTab("image");
                  toast.success(tt("branchSelected", { id: assetId }));
                }}
              />
            )}

            {/* Providers Tab */}
            {subTab === "providers" && (
              <ProvidersPanel
                status={providerStatus}
                settings={settings}
                onRefresh={refreshProviders}
                onSettingsSaved={(next) => setSettings(next)}
              />
            )}
          </div>

          {/* Right Sidebar: Live Job Queue & SKU Asset Gallery */}
          {subTab !== "providers" && (
            <div className="xl:col-span-4 space-y-5">
              {/* Jobs */}
              <div className="rounded-xl border border-glass-border bg-surface/80 p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-foreground">{t("sidebar.taskQueue")}</h3>
                  <span className="font-mono text-[0.6875rem] text-text-muted">{t("sidebar.jobsCount", { count: jobs.length })}</span>
                </div>
                {jobs.length === 0 ? (
                  <p className="text-xs text-text-muted">{t("sidebar.noJobs")}</p>
                ) : (
                  <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                    {jobs.map((job) => (
                      <div key={job.id} className="rounded-lg border border-border bg-elevated p-2.5 space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-foreground truncate">
                            {job.job_type} · {job.provider}
                          </span>
                          <span className={`rounded-full border px-2 py-0.5 text-[0.625rem] font-mono ${JOB_BADGE_CLASSES[job.status]}`}>
                            {job.status}
                          </span>
                        </div>
                        <div className="text-[0.6875rem] font-mono text-text-muted truncate">
                          {job.stage} ({job.progress}%)
                        </div>
                        {job.error && <div className="text-[0.6875rem] text-status-failed-fg break-words">{job.error}</div>}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Assets */}
              <div className="rounded-xl border border-glass-border bg-surface/80 p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-foreground">{t("sidebar.skuAssets")}</h3>
                  <span className="font-mono text-[0.6875rem] text-text-muted">{t("sidebar.filesCount", { count: assets.length })}</span>
                </div>
                {assets.length === 0 ? (
                  <p className="text-xs text-text-muted">{t("sidebar.noAssets")}</p>
                ) : (
                  <div className="grid grid-cols-2 gap-2.5 max-h-[460px] overflow-y-auto pr-1">
                    {assets.map((asset) => {
                      const isVideo = asset.mime_type.startsWith("video/");
                      const url = resolveCommerceMediaUrl(asset.file_url);
                      const isParent = parentAssetId === asset.id;
                      return (
                        <div
                          key={asset.id}
                          onClick={() => !isVideo && setParentAssetId(asset.id)}
                          className={`rounded-lg border overflow-hidden cursor-pointer bg-elevated ${
                            isParent ? "border-primary ring-1 ring-primary" : "border-border"
                          }`}
                        >
                          <div className="aspect-square bg-surface-inset relative">
                            {isVideo ? (
                              <video src={url} controls className="w-full h-full object-cover" />
                            ) : (
                              <img src={url} alt={asset.title} className="w-full h-full object-cover" />
                            )}
                          </div>
                          <div className="p-1.5 space-y-1">
                            <div className="text-[0.6875rem] font-medium text-foreground truncate">{asset.title || asset.kind}</div>
                            <div className="flex items-center justify-between text-[0.625rem] font-mono text-text-muted">
                              <span className="truncate">{asset.provider}</span>
                              <div className="flex items-center gap-1 flex-shrink-0">
                                <a
                                  href={url}
                                  download
                                  title={t("sidebar.downloadAssetAria")}
                                  aria-label={t("sidebar.downloadAssetAria")}
                                  className="inline-flex items-center justify-center rounded-md p-1.5 text-text-muted hover:text-primary hover:bg-surface transition-colors"
                                  onClick={(e) => e.stopPropagation()}
                                >
                                  <Download size={13} />
                                </a>
                                <button
                                  type="button"
                                  disabled={deletingAssetId === asset.id}
                                  title={t("sidebar.deleteAssetAria")}
                                  aria-label={t("sidebar.deleteAssetAria")}
                                  className="inline-flex items-center justify-center rounded-md p-1.5 text-text-muted hover:text-status-failed-fg hover:bg-surface disabled:opacity-50 transition-colors"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    void handleDeleteAsset(asset.id);
                                  }}
                                >
                                  {deletingAssetId === asset.id ? (
                                    <Loader2 size={13} className="animate-spin" />
                                  ) : (
                                    <Trash2 size={13} />
                                  )}
                                </button>
                              </div>
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
