"use client";

import { useMemo } from "react";
import { useTranslations } from "next-intl";
import { ArrowRight, ExternalLink, Film, Image as ImageIcon, Sparkles } from "lucide-react";
import { resolveCommerceMediaUrl, type LineageGraph } from "@/lib/commerceApi";

interface LineagePanelProps {
  lineage: LineageGraph | null;
  onBranchFromAsset: (assetId: string) => void;
}

export default function LineagePanel({ lineage, onBranchFromAsset }: LineagePanelProps) {
  const t = useTranslations("commerce.lineage");

  const columns = useMemo(() => {
    if (!lineage || lineage.nodes.length === 0) return [];
    const byId = new Map(lineage.nodes.map((n) => [n.id, n]));
    const depthMemo = new Map<string, number>();

    const getDepth = (id: string, visiting = new Set<string>()): number => {
      if (depthMemo.has(id)) return depthMemo.get(id)!;
      if (visiting.has(id)) return 0;
      visiting.add(id);
      const node = byId.get(id);
      if (!node || !node.parent_asset_id || !byId.has(node.parent_asset_id)) {
        depthMemo.set(id, 0);
        return 0;
      }
      const d = getDepth(node.parent_asset_id, visiting) + 1;
      depthMemo.set(id, d);
      return d;
    };

    const grouped = new Map<number, typeof lineage.nodes>();
    for (const n of lineage.nodes) {
      const d = getDepth(n.id);
      const list = grouped.get(d) || [];
      list.push(n);
      grouped.set(d, list);
    }
    return Array.from(grouped.entries()).sort((a, b) => a[0] - b[0]);
  }, [lineage]);

  if (!lineage || lineage.nodes.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-border p-10 text-center text-sm text-text-secondary">
        {t("empty")}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-foreground">{t("heading")}</h3>
          <p className="text-xs text-text-secondary">
            {t("summary", { nodes: lineage.nodes.length, edges: lineage.edges.length })}
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            window.location.hash = "#/atelier";
          }}
          className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs font-medium text-foreground hover:bg-hover-bg"
        >
          {t("openAtelier")} <ExternalLink size={13} />
        </button>
      </div>

      <div className="overflow-x-auto pb-2 px-0.5">
        <div className="flex items-start gap-3 xl:gap-4 min-w-max">
          {columns.map(([depth, nodes], colIdx) => (
            <div key={depth} className="flex items-start gap-3 xl:gap-4 shrink-0">
              {colIdx > 0 && (
                <div className="pt-16 shrink-0 text-text-muted">
                  <ArrowRight size={16} />
                </div>
              )}
              <div className="flex flex-col gap-3 w-52 2xl:w-64 shrink-0">
                <div className="font-mono text-[0.6875rem] uppercase tracking-wider text-text-muted px-1">
                  {depth === 0 ? t("sourceLayer") : t("genLayer", { depth })}
                </div>
                {nodes.map((node) => {
                  const isVideo = node.mime_type.startsWith("video/");
                  const url = resolveCommerceMediaUrl(node.file_url);
                  return (
                    <div
                      key={node.id}
                      className="rounded-xl border border-glass-border bg-surface/80 overflow-hidden shadow-sm"
                    >
                      <div className="relative aspect-[4/3] bg-surface-inset">
                        {isVideo ? (
                          <video src={url} controls className="w-full h-full object-cover" />
                        ) : (
                          <img src={url} alt={node.title} className="w-full h-full object-cover" />
                        )}
                        <span className="absolute top-2 left-2 max-w-[calc(100%-1rem)] truncate inline-flex items-center gap-1 rounded-full bg-black/75 px-2 py-0.5 text-[0.625rem] font-mono uppercase text-white border border-black/40 backdrop-blur-sm">
                          {isVideo ? <Film size={10} className="shrink-0" /> : <ImageIcon size={10} className="shrink-0" />}
                          {node.kind}
                        </span>
                      </div>
                      <div className="p-2.5 space-y-1.5">
                        <div className="text-xs font-semibold text-foreground truncate">{node.title}</div>
                        <div className="flex items-center justify-between text-[0.6875rem] font-mono text-text-muted">
                          <span className="truncate">{node.provider}</span>
                          <span>
                            {node.width && node.height
                              ? `${node.width}×${node.height}`
                              : node.duration_sec
                              ? `${node.duration_sec}s`
                              : ""}
                          </span>
                        </div>
                        {!isVideo && (
                          <button
                            type="button"
                            onClick={() => onBranchFromAsset(node.id)}
                            className="w-full inline-flex items-center justify-center gap-1 rounded-md border border-border bg-elevated px-2 py-1 text-[0.6875rem] font-medium text-foreground hover:border-primary hover:text-primary transition-colors"
                          >
                            <Sparkles size={11} /> {t("branchBtn")}
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
