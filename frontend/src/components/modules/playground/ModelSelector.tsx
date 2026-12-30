'use client';

import { useState, useRef, useEffect, useMemo } from 'react';
import { ChevronDown } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { usePlaygroundStore } from './usePlaygroundStore';
import { getModelsForMode, getModelDisplayInfo, type PlaygroundModelOption } from './playgroundModels';
import { resolvePlaygroundCatalogModelId } from './playgroundModelAliases';

export default function ModelSelector() {
  const mode = usePlaygroundStore((s) => s.mode);
  const modelId = usePlaygroundStore((s) => s.modelId);
  const setModelId = usePlaygroundStore((s) => s.setModelId);
  const t = useTranslations('playground');

  const [open, setOpen] = useState(false);
  const [showCloudModels, setShowCloudModels] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const availableModels = useMemo(() => getModelsForMode(mode), [mode]);
  const localModels = useMemo(
    () => availableModels.filter((m) => m.badges.includes('LOCAL')),
    [availableModels],
  );
  const cloudModels = useMemo(
    () => availableModels.filter((m) => !m.badges.includes('LOCAL')),
    [availableModels],
  );
  const resolvedModelId = useMemo(() => resolvePlaygroundCatalogModelId(modelId), [modelId]);
  const preferredDefault = useMemo(
    () => localModels[0] ?? availableModels[0] ?? null,
    [localModels, availableModels],
  );

  const selected = useMemo(() => {
    const matched = availableModels.find(
      (m) => resolvePlaygroundCatalogModelId(m.id) === resolvedModelId,
    );
    if (matched) {
      return {
        displayName: matched.displayName,
        family: matched.family,
        isLocal: matched.badges.includes('LOCAL'),
      };
    }
    const info = getModelDisplayInfo(modelId);
    if (info) {
      return {
        displayName: info.displayName,
        family: info.family,
        isLocal: info.family === 'comfyui',
      };
    }
    if (preferredDefault) {
      return {
        displayName: preferredDefault.displayName,
        family: preferredDefault.family,
        isLocal: preferredDefault.badges.includes('LOCAL'),
      };
    }
    return null;
  }, [availableModels, modelId, preferredDefault, resolvedModelId]);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    if (open) document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [open]);

  useEffect(() => {
    if (availableModels.length === 0) return;
    const matched = availableModels.find((m) => resolvePlaygroundCatalogModelId(m.id) === resolvedModelId);
    if (matched && matched.id !== modelId) {
      setModelId(matched.id);
      return;
    }
    if (!matched && preferredDefault) {
      setModelId(preferredDefault.id);
    }
  }, [availableModels, modelId, preferredDefault, resolvedModelId, setModelId]);

  function handleSelect(id: string) {
    setModelId(id);
    setOpen(false);
  }

  // Group cloud models by family when expanded
  const groupedCloudModels = useMemo(() => {
    const groups: { family: string; models: PlaygroundModelOption[] }[] = [];
    let currentFamily = '';
    for (const m of cloudModels) {
      if (m.family !== currentFamily) {
        currentFamily = m.family;
        groups.push({ family: currentFamily, models: [m] });
      } else {
        groups[groups.length - 1].models.push(m);
      }
    }
    return groups;
  }, [cloudModels]);

  const hasLocalModels = localModels.length > 0;
  const cloudExpanded = showCloudModels || !hasLocalModels;

  function renderModelRow(m: PlaygroundModelOption) {
    const active = resolvePlaygroundCatalogModelId(m.id) === resolvedModelId;
    return (
      <button
        key={m.id}
        type="button"
        onClick={() => handleSelect(m.id)}
        className={`flex items-center gap-[10px] w-full px-3 py-2 text-left transition-colors hover:bg-hover-bg ${
          active ? 'bg-elevated text-foreground' : 'text-foreground/80'
        }`}
      >
        <span className="flex-1 text-[0.8125rem] font-medium truncate">
          {m.displayName}
        </span>
        {m.badges.includes('LOCAL') && (
          <span className="text-[0.5rem] font-mono text-status-completed-fg bg-status-completed-bg border border-status-completed-border px-1.5 py-0.5 rounded uppercase tracking-wider shrink-0">
            {t('model.localBadge')}
          </span>
        )}
        {m.recommended && (
          <span className="text-[0.5rem] font-mono text-primary bg-primary/10 px-1.5 py-0.5 rounded uppercase tracking-wider shrink-0">
            {t('model.recommended')}
          </span>
        )}
        {active && <span className="text-primary shrink-0">✓</span>}
      </button>
    );
  }

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className={`flex items-center gap-[10px] w-full text-left cursor-pointer glass-input hover:border-foreground/30 bg-surface-inset rounded-[14px] ${
          open ? 'shadow-[var(--glow-primary)]' : ''
        }`}
      >
        <span className="w-2 h-2 rounded-full bg-primary shrink-0" />
        <span className="flex-1 text-[0.8125rem] font-medium text-foreground truncate">
          {selected?.displayName ?? t('model.selectPlaceholder')}
        </span>
        {selected?.isLocal ? (
          <span className="text-[0.5rem] font-mono text-status-completed-fg bg-status-completed-bg border border-status-completed-border px-1.5 py-0.5 rounded uppercase tracking-wider shrink-0">
            {t('model.localBadge')}
          </span>
        ) : (
          <span className="font-mono text-[0.625rem] text-text-muted uppercase tracking-wider shrink-0">
            {selected?.family ?? ''}
          </span>
        )}
        <ChevronDown
          className={`w-3 h-3 text-text-muted shrink-0 transition-transform ${
            open ? 'rotate-180' : ''
          }`}
        />
      </button>

      {open && (
        <div className="absolute top-full mt-1 w-full bg-elevated atelier-card border border-glass-border rounded-lg shadow-xl z-20 max-h-72 overflow-y-auto">
          {availableModels.length === 0 && (
            <div className="px-3 py-2 text-[0.75rem] text-text-muted">{t('model.noModels')}</div>
          )}

          {hasLocalModels && (
            <div>
              {cloudExpanded && (
                <div className="px-3 pt-2 pb-1">
                  <span className="font-mono text-[0.5625rem] text-text-muted uppercase tracking-[0.15em]">
                    {t('model.localGroup')}
                  </span>
                </div>
              )}
              {localModels.map(renderModelRow)}
            </div>
          )}

          {!hasLocalModels && cloudModels.length > 0 && (
            <div className="px-3 pt-2 pb-1 text-[0.625rem] text-text-muted">
              {t('model.cloudFallbackHint')}
            </div>
          )}

          {cloudModels.length > 0 && hasLocalModels && (
            <>
              <div className="border-t border-border-subtle mx-2" />
              <button
                type="button"
                onClick={() => setShowCloudModels((prev) => !prev)}
                aria-expanded={showCloudModels}
                className="flex items-center justify-between w-full px-3 py-2 text-[0.6875rem] font-medium text-text-secondary hover:text-foreground hover:bg-hover-bg transition-colors"
              >
                <span>
                  {showCloudModels
                    ? t('model.hideCloud')
                    : t('model.showCloud', { count: cloudModels.length })}
                </span>
                <ChevronDown
                  className={`w-3 h-3 text-text-muted transition-transform ${
                    showCloudModels ? 'rotate-180' : ''
                  }`}
                />
              </button>
            </>
          )}

          {cloudExpanded &&
            groupedCloudModels.map((group, gi) => (
              <div key={group.family}>
                {(gi > 0 || hasLocalModels) && <div className="border-t border-border-subtle mx-2" />}
                {groupedCloudModels.length > 1 && (
                  <div className="px-3 pt-2 pb-1">
                    <span className="font-mono text-[0.5625rem] text-text-muted uppercase tracking-[0.15em]">
                      {group.family}
                    </span>
                  </div>
                )}
                {group.models.map(renderModelRow)}
              </div>
            ))}
        </div>
      )}
    </div>
  );
}
