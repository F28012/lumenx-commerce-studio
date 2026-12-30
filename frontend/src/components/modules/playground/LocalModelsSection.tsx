'use client';

import { useCallback, useEffect, useState } from 'react';
import { ChevronDown, Cpu, ExternalLink, RefreshCw } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { playgroundApi, type PlaygroundLocalModelsResponse } from '@/lib/api';
import { LOCAL_QWEN_IMAGE_EDIT_ID, LOCAL_WAN22_I2V_ID, LOCAL_WAN22_T2V_ID, LOCAL_ZIMAGE_T2I_ID } from './localPlaygroundModels';
import { usePlaygroundStore } from './usePlaygroundStore';

const FOLDER_ORDER = [
  'diffusion_models',
  'loras',
  'text_encoders',
  'vae',
  'checkpoints',
  'upscale_models',
] as const;

export default function LocalModelsSection() {
  const t = useTranslations('playground.localModels');
  const setMode = usePlaygroundStore((s) => s.setMode);
  const setModelId = usePlaygroundStore((s) => s.setModelId);
  const [data, setData] = useState<PlaygroundLocalModelsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);

  const loadModels = useCallback(async () => {
    setLoading(true);
    setFetchError(null);
    try {
      const res = await playgroundApi.getLocalModels();
      setData(res);
    } catch (err) {
      setFetchError(err instanceof Error ? err.message : t('loadError'));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void loadModels();
  }, [loadModels]);

  const nonEmptyFolders = FOLDER_ORDER.filter((key) => (data?.models?.[key]?.length ?? 0) > 0);
  const runnable = data?.runnable ?? [];
  const hasZImage = runnable.length === 0 ? Boolean(data?.reachable) : runnable.includes('z_image_turbo');
  const hasQwenEdit = runnable.includes('qwen_image_edit_2511');
  const hasWan22 = runnable.length === 0 ? Boolean(data?.reachable) : runnable.includes('wan22_i2v');
  const device = data?.devices?.[0];
  const vramLabel =
    device?.vram_total_mb && device?.vram_free_mb != null
      ? `${(device.vram_free_mb / 1024).toFixed(1)} / ${(device.vram_total_mb / 1024).toFixed(1)} GB`
      : null;

  return (
    <section className="glass-panel atelier-card rounded-[20px] px-5 py-4">
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          className="flex items-center gap-2 text-left min-w-0 flex-1"
          aria-expanded={expanded}
        >
          <Cpu className="w-3.5 h-3.5 text-primary shrink-0" />
          <span className="font-mono text-[0.625rem] font-semibold uppercase tracking-[0.16em] text-text-secondary truncate">
            {t('title')}
          </span>
          {data?.reachable ? (
            <span className="rounded-full bg-status-completed-bg border border-status-completed-border px-1.5 py-0.5 text-[0.5625rem] font-mono text-status-completed-fg shrink-0">
              {t('online', { count: data.total_count })}
            </span>
          ) : data && !loading ? (
            <span className="rounded-full bg-status-failed-bg border border-status-failed-border px-1.5 py-0.5 text-[0.5625rem] font-mono text-status-failed-fg shrink-0">
              {t('offline')}
            </span>
          ) : null}
          <ChevronDown
            className={`w-3.5 h-3.5 text-text-muted shrink-0 transition-transform ${
              expanded ? 'rotate-180' : ''
            }`}
          />
        </button>

        <button
          type="button"
          onClick={() => void loadModels()}
          disabled={loading}
          title={t('refresh')}
          aria-label={t('refresh')}
          className="rounded-md p-1 text-text-muted hover:text-foreground hover:bg-hover-bg disabled:opacity-50 transition-colors"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>

      {expanded && (
        <div className="mt-3 space-y-2.5 text-xs">
          {loading && !data && (
            <p className="text-[0.6875rem] text-text-muted">{t('checking')}</p>
          )}

          {fetchError && (
            <p className="text-[0.6875rem] text-status-failed-fg break-words">{fetchError}</p>
          )}

          {data && !data.reachable && !fetchError && (
            <p className="text-[0.6875rem] text-text-muted break-words">
              {data.error || t('offlineHint', { url: data.base_url })}
            </p>
          )}

          {data?.reachable && (
            <>
              {device?.name && (
                <div className="rounded-lg border border-border-subtle bg-surface-inset px-2.5 py-1.5 font-mono text-[0.625rem] text-text-secondary flex items-center justify-between gap-2">
                  <span className="truncate">{device.name.replace(/^cuda:\d+\s*/i, '').replace(/\s*:\s*cudaMallocAsync/i, '')}</span>
                  {vramLabel && <span className="shrink-0 text-text-muted">{vramLabel}</span>}
                </div>
              )}

              {nonEmptyFolders.length === 0 ? (
                <p className="text-[0.6875rem] text-text-muted">{t('empty')}</p>
              ) : (
                <div className="space-y-2 max-h-56 overflow-y-auto pr-1 scrollbar-thin">
                  {nonEmptyFolders.map((folder) => {
                    const items = data.models[folder] || [];
                    return (
                      <div key={folder} className="space-y-1">
                        <div className="flex items-center justify-between text-[0.625rem] font-mono text-text-muted uppercase tracking-wider">
                          <span>{t(`folders.${folder}`)}</span>
                          <span>{items.length}</span>
                        </div>
                        <ul className="space-y-1">
                          {items.map((name) => (
                            <li
                              key={`${folder}:${name}`}
                              title={name}
                              className="rounded-md border border-border-subtle bg-surface/60 px-2 py-1 font-mono text-[0.625rem] text-foreground/90 truncate"
                            >
                              {name}
                            </li>
                          ))}
                        </ul>
                      </div>
                    );
                  })}
                </div>
              )}

              <div className="space-y-2 border-t border-border-subtle pt-2">
                <p className="text-[0.625rem] text-text-muted leading-snug">
                  {t('useInPlaygroundHint')}
                </p>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    disabled={!hasZImage}
                    onClick={() => {
                      setMode('t2i');
                      setModelId(LOCAL_ZIMAGE_T2I_ID);
                    }}
                    className="rounded-md border border-border bg-elevated px-2 py-1 text-[0.625rem] font-medium text-foreground hover:border-primary hover:text-primary disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                  >
                    {t('useImage')}
                  </button>
                  <button
                    type="button"
                    disabled={!hasQwenEdit}
                    onClick={() => {
                      setMode('i2i');
                      setModelId(LOCAL_QWEN_IMAGE_EDIT_ID);
                    }}
                    className="rounded-md border border-border bg-elevated px-2 py-1 text-[0.625rem] font-medium text-foreground hover:border-primary hover:text-primary disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                  >
                    {t('useQwenEdit')}
                  </button>
                  <button
                    type="button"
                    disabled={!(hasZImage && hasWan22)}
                    onClick={() => {
                      setMode('t2v');
                      setModelId(LOCAL_WAN22_T2V_ID);
                    }}
                    className="rounded-md border border-border bg-elevated px-2 py-1 text-[0.625rem] font-medium text-foreground hover:border-primary hover:text-primary disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                  >
                    {t('useTextToVideo')}
                  </button>
                  <button
                    type="button"
                    disabled={!hasWan22}
                    onClick={() => {
                      setMode('i2v');
                      setModelId(LOCAL_WAN22_I2V_ID);
                    }}
                    className="rounded-md border border-border bg-elevated px-2 py-1 text-[0.625rem] font-medium text-foreground hover:border-primary hover:text-primary disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                  >
                    {t('useVideo')}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      window.location.hash = '#/commerce';
                    }}
                    className="ml-auto inline-flex items-center gap-1 text-[0.625rem] text-text-muted hover:text-primary transition-colors"
                  >
                    {t('openCommerce')} <ExternalLink className="w-2.5 h-2.5" />
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </section>
  );
}
