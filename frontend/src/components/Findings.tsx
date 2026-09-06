/**
 * Shared result-panel pieces used by all three analyzers.
 *
 * Extracted so the evidence-first presentation stays identical everywhere:
 * an empty recommendation list renders as "no significant issue detected"
 * rather than as a blank card, and unverifiable advice is visibly marked
 * conditional instead of reading as an instruction.
 *
 * Visual language (slate cards, violet accents, motion) matches the existing
 * pages — this is a refactor of markup that was already duplicated, not a
 * redesign.
 */

import { motion } from 'framer-motion';
import { AlertCircle, CheckCircle, Info, Lightbulb, Star } from 'lucide-react';
import type { Recommendation } from '../types';
import { PRIORITY_RANK } from '../types';

const PRIORITY_STYLE: Record<string, string> = {
  high: 'bg-red-500/10 border-red-500/25 text-red-300',
  medium: 'bg-amber-500/10 border-amber-500/25 text-amber-300',
  low: 'bg-slate-700/40 border-slate-600/40 text-slate-400',
};

export function Panel({ icon, title, children }: {
  icon: React.ReactNode; title: string; children: React.ReactNode;
}) {
  return (
    <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
      <div className="flex items-center gap-2 mb-4">
        {icon}
        <h3 className="text-base font-semibold text-white">{title}</h3>
      </div>
      {children}
    </div>
  );
}

export function EmptyState({ text }: { text: string }) {
  return (
    <div className="flex items-start gap-2.5 text-sm text-slate-400">
      <CheckCircle size={15} className="text-emerald-500 flex-shrink-0 mt-0.5" />
      {text}
    </div>
  );
}

/** Recommendations, ordered by real priority rather than array position. */
export function RecommendationList({ items, emptyText }: {
  items: Recommendation[];
  emptyText: string;
}) {
  if (!items.length) return <EmptyState text={emptyText} />;

  const sorted = [...items].sort(
    (a, b) => PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority]
  );

  return (
    <ul className="space-y-3">
      {sorted.map((item, i) => (
        <motion.li
          key={i}
          initial={{ opacity: 0, x: -10 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ delay: i * 0.07 }}
          className="bg-slate-800/40 border border-slate-800 rounded-xl px-4 py-3"
        >
          <div className="flex items-start gap-2.5">
            <span className={`text-[10px] uppercase tracking-wider font-semibold px-2 py-0.5 rounded-full border flex-shrink-0 mt-0.5 ${PRIORITY_STYLE[item.priority] ?? PRIORITY_STYLE.medium}`}>
              {item.priority}
            </span>
            <div className="min-w-0">
              <p className="text-sm text-slate-200 leading-relaxed">{item.recommendation}</p>
              {item.issue && (
                <p className="text-xs text-slate-500 mt-1.5">
                  <span className="text-slate-600">Observed: </span>{item.issue}
                </p>
              )}
              {item.reason && (
                <p className="text-xs text-slate-500 mt-0.5">
                  <span className="text-slate-600">Why: </span>{item.reason}
                </p>
              )}
              {item.conditional && (
                <p className="text-[11px] text-amber-400/80 mt-1.5 italic">
                  Only applies if this reflects your actual experience.
                </p>
              )}
            </div>
          </div>
        </motion.li>
      ))}
    </ul>
  );
}

export function StrengthList({ items, emptyText }: { items: string[]; emptyText: string }) {
  if (!items.length) return <EmptyState text={emptyText} />;
  return (
    <ul className="space-y-3">
      {items.map((item, i) => (
        <motion.li
          key={i}
          initial={{ opacity: 0, x: -10 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ delay: i * 0.07 }}
          className="flex items-start gap-2.5 text-sm text-slate-300"
        >
          <CheckCircle size={15} className="text-emerald-500 flex-shrink-0 mt-0.5" />
          {item}
        </motion.li>
      ))}
    </ul>
  );
}

export function IssueList({ items, emptyText }: { items: string[]; emptyText: string }) {
  if (!items.length) return <EmptyState text={emptyText} />;
  return (
    <ul className="space-y-3">
      {items.map((item, i) => (
        <motion.li
          key={i}
          initial={{ opacity: 0, x: -10 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ delay: i * 0.07 }}
          className="flex items-start gap-2.5 text-sm text-slate-300"
        >
          <div className="w-1.5 h-1.5 rounded-full bg-red-400 flex-shrink-0 mt-1.5" />
          {item}
        </motion.li>
      ))}
    </ul>
  );
}

/**
 * What the analysis could NOT determine. Surfacing this is the point: it is
 * how the product avoids passing off an unmeasured dimension as a finding.
 */
export function EvidenceNotes({ notes }: { notes: string[] }) {
  if (!notes.length) return null;
  return (
    <div className="bg-slate-900/60 border border-slate-800 rounded-2xl p-5">
      <div className="flex items-center gap-2 mb-3">
        <Info size={15} className="text-slate-500" />
        <h3 className="text-sm font-semibold text-slate-300">What this analysis could not determine</h3>
      </div>
      <ul className="space-y-2">
        {notes.map((note, i) => (
          <li key={i} className="flex items-start gap-2.5 text-xs text-slate-500 leading-relaxed">
            <span className="text-slate-700 mt-0.5">•</span>
            {note}
          </li>
        ))}
      </ul>
    </div>
  );
}

// Exported as components rather than a constant object so this module stays
// component-only (keeps React Fast Refresh working).
export const RecommendationIcon = () => <Lightbulb size={16} className="text-yellow-400" />;
export const StrengthIcon = () => <Star size={16} className="text-emerald-400" />;
export const IssueIcon = () => <AlertCircle size={15} className="text-red-400" />;
