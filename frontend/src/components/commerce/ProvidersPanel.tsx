"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Cpu, Cloud, RefreshCw, Save, XCircle } from "lucide-react";
import { commerceApi, type CommerceSettings, type ProviderStatusResponse } from "@/lib/commerceApi";
import { toast } from "@/store/toastStore";

const COMFY_SLOTS = ["cutout", "scene", "tryon", "inpaint", "upscale", "i2v"] as const;

interface ProvidersPanelProps {
  status: ProviderStatusResponse | null;
  settings: CommerceSettings | null;
  onRefresh: (probe: boolean) => Promise<void>;
  onSettingsSaved: (next: CommerceSettings) => void;
}

export default function ProvidersPanel({ status, settings, onRefresh, onSettingsSaved }: ProvidersPanelProps) {
  const [probing, setProbing] = useState(false);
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
      toast.success("Provider health & model discovery completed (zero quota consumed).");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Probe failed");
    } finally {
      setProbing(false);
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
      toast.error(`Invalid workflow JSON: ${err instanceof Error ? err.message : String(err)}`);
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
      toast.success(`Saved provider settings & ComfyUI '${activeSlot}' workflow.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-foreground">Dual-Mode Providers & Local Runtime</h3>
          <p className="text-xs text-text-secondary">
            Cloud API (`api.new.bi`) first, plus local ComfyUI GPU slots. Keys stay server-side only.
          </p>
        </div>
        <button
          type="button"
          onClick={handleProbe}
          disabled={probing}
          className="inline-flex items-center gap-2 rounded-lg bg-primary px-3.5 py-2 text-xs font-medium text-foreground hover:bg-primary/90 disabled:opacity-50"
        >
          <RefreshCw size={13} className={probing ? "animate-spin" : ""} />
          Probe Connectivity & Models (Free)
        </button>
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
                <CheckCircle2 size={11} /> Key Set
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-status-failed-bg border border-status-failed-border px-2 py-0.5 text-[0.6875rem] text-status-failed-fg">
                <XCircle size={11} /> Key Missing
              </span>
            )}
          </div>
          <div className="text-xs text-text-secondary space-y-1">
            <div>Base URL: <span className="font-mono text-foreground">{status?.newbi.base_url}</span></div>
            <div>
              Reachable:{" "}
              <span className="font-mono text-foreground">
                {status?.newbi.reachable === null ? "Not probed yet" : status?.newbi.reachable ? "Yes (200)" : "No"}
              </span>
            </div>
            <div>Image models: <span className="font-mono">{status?.newbi.image_models.join(", ") || "—"}</span></div>
            <div className="break-words">Video models: <span className="font-mono">{status?.newbi.video_models.join(", ") || "—"}</span></div>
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
              {status?.comfyui.reachable === true ? "Online" : status?.comfyui.reachable === false ? "Offline" : "Standby"}
            </span>
          </div>
          <div className="text-xs text-text-secondary space-y-1">
            <div>Endpoint: <span className="font-mono text-foreground">{status?.comfyui.base_url}</span></div>
            <div>Configured slots: <span className="font-mono">{status?.comfyui.configured_workflows.join(", ") || "None yet"}</span></div>
            {status?.comfyui.devices?.length ? (
              <div>GPU: <span className="font-mono">{status.comfyui.devices.map((d) => `${d.name} (${d.vram_total_mb}MB)`).join(", ")}</span></div>
            ) : null}
            {status?.comfyui.error && <div className="text-text-muted">{status.comfyui.error}</div>}
          </div>
        </div>

        {/* FFmpeg Card */}
        <div className="rounded-xl border border-glass-border bg-surface/80 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="text-sm font-semibold text-foreground">Local Media Runtime</div>
            {status?.ffmpeg.available ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-status-completed-bg border border-status-completed-border px-2 py-0.5 text-[0.6875rem] text-status-completed-fg">
                <CheckCircle2 size={11} /> Ready
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-status-failed-bg border border-status-failed-border px-2 py-0.5 text-[0.6875rem] text-status-failed-fg">
                <XCircle size={11} /> Missing
              </span>
            )}
          </div>
          <div className="text-xs text-text-secondary space-y-1">
            <div className="truncate">FFmpeg: <span className="font-mono text-foreground">{status?.ffmpeg.version || "Not found"}</span></div>
            <div className="truncate">Storage: <span className="font-mono text-foreground">{status?.storage_root}</span></div>
            <div>Local free ops: Pillow 2000px white-bg, Lanczos upscale, FFmpeg xfade storyboard MP4.</div>
          </div>
        </div>
      </div>

      {/* Config editor */}
      <div className="rounded-xl border border-glass-border bg-surface/80 p-5 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <label className="space-y-1 text-xs">
            <span className="font-medium text-foreground">api.new.bi Base URL</span>
            <input value={newbiUrl} onChange={(e) => setNewbiUrl(e.target.value)} className="glass-input w-full text-xs font-mono" />
          </label>
          <label className="space-y-1 text-xs">
            <span className="font-medium text-foreground">ComfyUI Base URL</span>
            <input value={comfyUrl} onChange={(e) => setComfyUrl(e.target.value)} className="glass-input w-full text-xs font-mono" />
          </label>
        </div>

        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-medium text-foreground">ComfyUI API Workflow JSON Template</div>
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
            Supported placeholders: <code>{"{{PRODUCT_IMAGE}}"}</code>, <code>{"{{PROMPT}}"}</code>,{" "}
            <code>{"{{NEGATIVE_PROMPT}}"}</code>, <code>{"{{WIDTH}}"}</code>, <code>{"{{HEIGHT}}"}</code>,{" "}
            <code>{"{{SEED}}"}</code>, <code>{"{{DURATION}}"}</code>.
          </p>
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
            className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-xs font-medium text-foreground hover:bg-primary/90 disabled:opacity-50"
          >
            <Save size={13} /> {saving ? "Saving..." : "Save Provider Settings"}
          </button>
        </div>
      </div>
    </div>
  );
}
