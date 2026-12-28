"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { CheckCircle2, Cpu, Cloud, RefreshCw, Save, Wand2, XCircle } from "lucide-react";
import { commerceApi, type CommerceSettings, type ProviderStatusResponse } from "@/lib/commerceApi";
import { toast } from "@/store/toastStore";

const COMFY_SLOTS = ["cutout", "scene", "scene_t2i", "tryon", "inpaint", "upscale", "i2v"] as const;

interface ProvidersPanelProps {
  status: ProviderStatusResponse | null;
  settings: CommerceSettings | null;
  onRefresh: (probe: boolean) => Promise<void>;
  onSettingsSaved: (next: CommerceSettings) => void;
}

export default function ProvidersPanel({ status, settings, onRefresh, onSettingsSaved }: ProvidersPanelProps) {
  const t = useTranslations("commerce.providers");
  const tt = useTranslations("commerce.toasts");

  const [probing, setProbing] = useState(false);
  const [applyingPresets, setApplyingPresets] = useState(false);
  const [saving, setSaving] = useState(false);
  const [comfyUrl, setComfyUrl] = useState(settings?.comfyui_base_url || "http://127.0.0.1:8188");
  const [newbiUrl, setNewbiUrl] = useState(settings?.newbi_base_url || "https://api.new.bi");
  const [activeSlot, setActiveSlot] = useState<(typeof COMFY_SLOTS)[number]>("scene");
  const [workflowDraft, setWorkflowDraft] = useState("{}");

  useEffect(() => {
    if (!settings) return;
    setComfyUrl(settings.comfyui_base_url || "http://127.0.0.1:8188");
    setNewbiUrl(settings.newbi_base_url || "https://api.new.bi");
    const wf = settings.comfyui_workflows?.[activeSlot] || {};
    setWorkflowDraft(JSON.stringify(wf, null, 2));
  }, [settings, activeSlot]);

  const handleProbe = async () => {
    setProbing(true);
    try {
      await onRefresh(true);
      toast.success(tt("probeDone"));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("probeFailed"));
    } finally {
      setProbing(false);
    }
  };

  const handleApplyLocalPresets = async () => {
    setApplyingPresets(true);
    try {
      const result = await commerceApi.applyComfyUILocalPresets(true);
      onSettingsSaved(result.settings);
      await onRefresh(true);
      if (result.applied_slots.length > 0) {
        toast.success(
          tt("comfyPresetsApplied", {
            count: result.applied_slots.length,
            slots: result.applied_slots.join(", "),
          })
        );
      } else {
        toast.error(result.message || tt("comfyPresetsEmpty"));
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("comfyPresetsFailed"));
    } finally {
      setApplyingPresets(false);
    }
  };

  const handleSave = async () => {
    let parsedWorkflow: Record<string, unknown> = {};
    try {
      const candidate = JSON.parse(workflowDraft.trim() || "{}");
      if (!candidate || typeof candidate !== "object" || Array.isArray(candidate)) {
        throw new Error("Workflow must be a JSON object.");
      }
      parsedWorkflow = candidate as Record<string, unknown>;
    } catch (err) {
      toast.error(tt("invalidWorkflow", { error: err instanceof Error ? err.message : String(err) }));
      return;
    }

    setSaving(true);
    try {
      const mergedWorkflows = {
        ...(settings?.comfyui_workflows || {}),
        [activeSlot]: parsedWorkflow,
      };
      const updated = await commerceApi.updateSettings({
        newbi_base_url: newbiUrl.trim(),
        comfyui_base_url: comfyUrl.trim(),
        comfyui_workflows: mergedWorkflows,
      });
      onSettingsSaved(updated);
      toast.success(tt("savedSettings", { slot: activeSlot }));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : tt("saveSettingsFailed"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-foreground">{t("heading")}</h3>
          <p className="text-xs text-text-secondary">{t("subtitle")}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleApplyLocalPresets}
            disabled={applyingPresets}
            className="inline-flex items-center gap-2 rounded-lg border border-border bg-elevated px-3.5 py-2 text-xs font-medium text-foreground hover:bg-hover-bg disabled:opacity-50 transition-colors"
          >
            <Wand2 size={13} className={applyingPresets ? "animate-pulse" : ""} />
            {applyingPresets ? t("autoConfigRunning") : t("autoConfigBtn")}
          </button>
          <button
            type="button"
            onClick={handleProbe}
            disabled={probing}
            className="inline-flex items-center gap-2 rounded-lg bg-primary px-3.5 py-2 text-xs font-semibold text-on-accent hover:bg-primary-hover disabled:opacity-50 transition-colors"
          >
            <RefreshCw size={13} className={probing ? "animate-spin" : ""} />
            {t("probeBtn")}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* New.bi Card */}
        <div className="rounded-xl border border-glass-border bg-surface/80 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="inline-flex items-center gap-2 text-sm font-semibold text-foreground">
              <Cloud size={16} className="text-primary" /> api.new.bi
            </div>
            {status?.newbi.configured ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-status-completed-bg border border-status-completed-border px-2 py-0.5 text-[0.6875rem] text-status-completed-fg">
                <CheckCircle2 size={11} /> {t("keySet")}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-status-failed-bg border border-status-failed-border px-2 py-0.5 text-[0.6875rem] text-status-failed-fg">
                <XCircle size={11} /> {t("keyMissing")}
              </span>
            )}
          </div>
          <div className="text-xs text-text-secondary space-y-1">
            <div>{t("baseUrl")} <span className="font-mono text-foreground">{status?.newbi.base_url}</span></div>
            <div>
              {t("reachable")}{" "}
              <span className="font-mono text-foreground">
                {status?.newbi.reachable === null ? t("notProbed") : status?.newbi.reachable ? t("yes") : t("no")}
              </span>
            </div>
            <div>{t("imageModels")} <span className="font-mono">{status?.newbi.image_models.join(", ") || "—"}</span></div>
            <div className="break-words">{t("videoModels")} <span className="font-mono">{status?.newbi.video_models.join(", ") || "—"}</span></div>
            {status?.newbi.error && <div className="text-status-failed-fg">{status.newbi.error}</div>}
          </div>
        </div>

        {/* ComfyUI Card */}
        <div className="rounded-xl border border-glass-border bg-surface/80 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="inline-flex items-center gap-2 text-sm font-semibold text-foreground">
              <Cpu size={16} className="text-primary" /> ComfyUI Local GPU
            </div>
            <span className="rounded-full border border-border bg-elevated px-2 py-0.5 text-[0.6875rem] font-mono text-text-secondary">
              {status?.comfyui.reachable === true ? t("online") : status?.comfyui.reachable === false ? t("offline") : t("standby")}
            </span>
          </div>
          <div className="text-xs text-text-secondary space-y-1">
            <div>{t("endpoint")} <span className="font-mono text-foreground">{status?.comfyui.base_url}</span></div>
            <div>{t("configuredSlots")} <span className="font-mono">{status?.comfyui.configured_workflows.join(", ") || t("noneYet")}</span></div>
            {status?.comfyui.detected_presets?.length ? (
              <div>
                {t("detectedModels")}{" "}
                <span className="font-mono text-foreground">
                  {status.comfyui.detected_presets.map((p) => p.label).join(" · ")}
                </span>
              </div>
            ) : null}
            {status?.comfyui.devices?.length ? (
              <div>GPU: <span className="font-mono">{status.comfyui.devices.map((d) => `${d.name} (${d.vram_total_mb}MB)`).join(", ")}</span></div>
            ) : null}
            {status?.comfyui.error && <div className="text-text-muted">{status.comfyui.error}</div>}
          </div>
        </div>

        {/* FFmpeg Card */}
        <div className="rounded-xl border border-glass-border bg-surface/80 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="text-sm font-semibold text-foreground">{t("localRuntime")}</div>
            {status?.ffmpeg.available ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-status-completed-bg border border-status-completed-border px-2 py-0.5 text-[0.6875rem] text-status-completed-fg">
                <CheckCircle2 size={11} /> {t("ready")}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-status-failed-bg border border-status-failed-border px-2 py-0.5 text-[0.6875rem] text-status-failed-fg">
                <XCircle size={11} /> {t("missing")}
              </span>
            )}
          </div>
          <div className="text-xs text-text-secondary space-y-1">
            <div className="truncate">FFmpeg: <span className="font-mono text-foreground">{status?.ffmpeg.version || t("notFound")}</span></div>
            <div className="truncate">{t("storage")} <span className="font-mono text-foreground">{status?.storage_root}</span></div>
            <div>{t("localOps")}</div>
          </div>
        </div>
      </div>

      {/* Config editor */}
      <div className="rounded-xl border border-glass-border bg-surface/80 p-5 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <label className="space-y-1 text-xs">
            <span className="font-medium text-foreground">{t("newbiUrlLabel")}</span>
            <input value={newbiUrl} onChange={(e) => setNewbiUrl(e.target.value)} className="glass-input w-full text-xs font-mono" />
          </label>
          <label className="space-y-1 text-xs">
            <span className="font-medium text-foreground">{t("comfyUrlLabel")}</span>
            <input value={comfyUrl} onChange={(e) => setComfyUrl(e.target.value)} className="glass-input w-full text-xs font-mono" />
          </label>
        </div>

        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-medium text-foreground">{t("workflowHeading")}</div>
            <div className="flex flex-wrap gap-1.5">
              {COMFY_SLOTS.map((slot) => (
                <button
                  key={slot}
                  type="button"
                  onClick={() => setActiveSlot(slot)}
                  className={`rounded-md px-2.5 py-1 text-[0.6875rem] font-mono border transition-colors ${
                    activeSlot === slot
                      ? "border-primary bg-primary/15 text-foreground"
                      : "border-border bg-elevated text-text-secondary hover:text-foreground"
                  }`}
                >
                  {slot}
                </button>
              ))}
            </div>
          </div>
          <p className="text-[0.6875rem] text-text-muted">
            {t("placeholders")} <code>{"{{PRODUCT_IMAGE}}"}</code>, <code>{"{{PROMPT}}"}</code>,{" "}
            <code>{"{{NEGATIVE_PROMPT}}"}</code>, <code>{"{{WIDTH}}"}</code>, <code>{"{{HEIGHT}}"}</code>,{" "}
            <code>{"{{SEED}}"}</code>, <code>{"{{DURATION}}"}</code>, <code>{"{{FRAME_COUNT}}"}</code>, <code>{"{{FPS}}"}</code>.
          </p>
          {status?.comfyui.preset_notes?.[activeSlot] && (
            <div className="rounded-md border border-border bg-elevated px-2.5 py-1.5 text-[0.6875rem] text-text-secondary">
              {status.comfyui.preset_notes[activeSlot]}
            </div>
          )}
          <textarea
            rows={10}
            value={workflowDraft}
            onChange={(e) => setWorkflowDraft(e.target.value)}
            className="glass-input w-full font-mono text-xs"
            placeholder='{"1": {"class_type": "LoadImage", "inputs": {"image": "{{PRODUCT_IMAGE}}"}}}'
          />
        </div>

        <div className="flex justify-end">
          <button
            type="button"
            onClick={handleSave}
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-on-accent hover:bg-primary-hover disabled:opacity-50 transition-colors"
          >
            <Save size={13} /> {saving ? t("saving") : t("saveBtn")}
          </button>
        </div>
      </div>
    </div>
  );
}
