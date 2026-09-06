import { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { Globe, AlertCircle, ArrowRight, Link, Image, FileText, Tag, Info, Briefcase } from 'lucide-react';
import AppShell from '../components/AppShell';
import ScoreRing from '../components/ScoreRing';
import {
  EvidenceNotes, IssueIcon, IssueList, Panel, RecommendationIcon, RecommendationList,
  StrengthIcon, StrengthList,
} from '../components/Findings';
import { api } from '../services/api';
import { savePortfolio, loadPortfolio } from '../utils/analysisStore';
import type { PortfolioResult } from '../types';

const LOADING_STEPS = [
  'Fetching your portfolio…',
  'Parsing HTML structure…',
  'Evaluating UX & accessibility…',
  'Running AI content review…',
];

function scoreColor(s: number | null) {
  if (s === null) return '#334155';
  if (s >= 75) return '#34d399';
  if (s >= 50) return '#60a5fa';
  if (s >= 25) return '#f59e0b';
  return '#f87171';
}

function MetaStat({ icon, label, value, warn }: { icon: React.ReactNode; label: string; value: string | number; warn?: boolean }) {
  return (
    <div className="flex items-center gap-3 bg-slate-800/60 border border-slate-700/60 rounded-xl px-4 py-3">
      <div className={`flex-shrink-0 ${warn ? 'text-amber-400' : 'text-slate-400'}`}>{icon}</div>
      <div>
        <p className="text-xs text-slate-500">{label}</p>
        <p className={`text-sm font-semibold ${warn ? 'text-amber-300' : 'text-white'}`}>{value}</p>
      </div>
    </div>
  );
}

export default function PortfolioAnalyzer() {
  const [searchParams] = useSearchParams();
  const forceReanalyze = searchParams.get('reanalyze') === '1';
  const stored = !forceReanalyze ? loadPortfolio() : null;

  const [url, setUrl] = useState(stored?.url ?? '');
  const [status, setStatus] = useState<'idle' | 'loading' | 'success' | 'error'>(stored ? 'success' : 'idle');
  const [result, setResult] = useState<PortfolioResult | null>(stored);
  const [error, setError] = useState('');
  const [step, setStep] = useState(0);

  useEffect(() => {
    if (status !== 'loading') return;
    setStep(0);
    const timers = LOADING_STEPS.map((_, i) => setTimeout(() => setStep(i), i * 1400));
    return () => timers.forEach(clearTimeout);
  }, [status]);

  const handleAnalyse = async () => {
    const trimmed = url.trim();
    if (!trimmed) return;
    setStatus('loading');
    setError('');
    setResult(null);
    try {
      const data = await api.analyzePortfolio(trimmed) as PortfolioResult;
      savePortfolio(data);
      setResult(loadPortfolio() ?? data);
      setStatus('success');
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Analysis failed. Please try again.');
      setStatus('error');
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') handleAnalyse();
  };

  const isIdle = status === 'idle';

  return (
    <AppShell>
      <div className={isIdle ? 'max-w-5xl mx-auto min-h-[calc(100vh-14rem)] flex flex-col justify-center pt-16' : 'max-w-5xl mx-auto'}>
        {/* Header */}
        <div className={isIdle ? 'mb-10 text-center' : 'mb-8 text-center'}>
          <div className={isIdle ? 'flex flex-col items-center gap-4 mb-2' : 'flex flex-col items-center gap-3 mb-2'}>
            <div className={isIdle ? 'w-14 h-14 rounded-2xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center' : 'w-10 h-10 rounded-xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center'}>
              <Globe size={isIdle ? 26 : 20} className="text-emerald-400" />
            </div>
            <div>
              <h1 className={isIdle ? 'text-3xl font-bold text-white' : 'text-2xl font-bold text-white'}>Portfolio Analyzer</h1>
              <p className={isIdle ? 'text-slate-400 text-base mt-1' : 'text-slate-400 text-sm'}>Evidence-based review of structure, accessibility, SEO and developer career presentation</p>
            </div>
          </div>
        </div>

        {/* URL input */}
        <div className={isIdle ? 'max-w-2xl mb-8 mx-auto w-full' : 'max-w-xl mb-8 mx-auto w-full'}>
          <div className="flex flex-col sm:flex-row gap-3">
            <div className="relative flex-1 min-w-0">
              <Globe size={isIdle ? 19 : 16} className="absolute left-4 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
              <input
                type="url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="https://yourportfolio.com"
                disabled={status === 'loading'}
                className={isIdle
                  ? 'w-full bg-slate-900 border border-slate-700 rounded-xl pl-12 pr-4 py-[1.15rem] text-white placeholder-slate-600 focus:outline-none focus:border-emerald-500 transition-colors text-[1.05rem] disabled:opacity-50'
                  : 'w-full bg-slate-900 border border-slate-700 rounded-xl pl-9 pr-4 py-3 text-white placeholder-slate-600 focus:outline-none focus:border-emerald-500 transition-colors text-sm disabled:opacity-50'}
              />
            </div>
            <button
              onClick={handleAnalyse}
              disabled={!url.trim() || status === 'loading'}
              className={isIdle
                ? 'bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 disabled:cursor-not-allowed text-white font-bold px-7 py-[1.15rem] rounded-xl transition-colors flex items-center justify-center gap-2 whitespace-nowrap text-[1.05rem] shadow-lg shadow-emerald-600/30 hover:shadow-emerald-500/40 w-full sm:w-auto'
                : 'bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 disabled:cursor-not-allowed text-white font-semibold px-5 py-3 rounded-xl transition-colors flex items-center justify-center gap-2 whitespace-nowrap text-sm w-full sm:w-auto'}
            >
              Analyse <ArrowRight size={isIdle ? 19 : 15} />
            </button>
          </div>
          <p className="text-xs text-slate-500 mt-2 pl-1">Works with any public website — portfolio, personal site, or project page</p>
        </div>

      <AnimatePresence>
        {/* Loading */}
        {status === 'loading' && (
          <motion.div
            key="loading"
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className="bg-slate-900 border border-slate-800 rounded-2xl p-8 max-w-md mx-auto"
          >
            <div className="flex items-center gap-3 mb-6 min-w-0">
              <div className="w-8 h-8 border-2 border-slate-700 border-t-emerald-500 rounded-full animate-spin flex-shrink-0" />
              <span className="text-white font-medium truncate">{url}</span>
            </div>
            <div className="space-y-3">
              {LOADING_STEPS.map((s, i) => (
                <div key={s} className="flex items-center gap-3">
                  <div className={`w-5 h-5 rounded-full border flex items-center justify-center flex-shrink-0 transition-all duration-300 ${
                    i < step ? 'bg-emerald-500 border-emerald-500' :
                    i === step ? 'border-emerald-500 bg-emerald-500/20' :
                    'border-slate-700'
                  }`}>
                    {i < step && (
                      <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
                        <path d="M2 5L4 7L8 3" stroke="white" strokeWidth="1.5" strokeLinecap="round" />
                      </svg>
                    )}
                    {i === step && <div className="w-2 h-2 bg-emerald-400 rounded-full animate-pulse" />}
                  </div>
                  <span className={`text-sm ${i <= step ? 'text-slate-200' : 'text-slate-600'}`}>{s}</span>
                </div>
              ))}
            </div>
          </motion.div>
        )}

        {/* Error */}
        {status === 'error' && (
          <motion.div
            key="error"
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            className="flex items-center gap-3 bg-red-500/10 border border-red-500/30 rounded-xl px-5 py-4 text-sm text-red-400 max-w-lg mx-auto"
          >
            <AlertCircle size={16} className="flex-shrink-0" />
            {error}
          </motion.div>
        )}

        {/* Results */}
        {status === 'success' && result && (
          <motion.div
            key="results"
            initial={{ opacity: 0, y: 24 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5 }}
            className="space-y-6"
          >
            {/* Scores */}
            <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
              <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 mb-6">
                <div className="min-w-0 max-w-full">
                  <h3 className="text-lg font-semibold text-white">Score Breakdown</h3>
                  <a
                    href={result.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-xs text-emerald-400 hover:text-emerald-300 transition-colors truncate block max-w-full"
                  >
                    {result.url}
                  </a>
                </div>
                <div className="text-right flex-shrink-0">
                  <span className="text-3xl font-black" style={{ color: scoreColor(result.overallScore) }}>
                    {result.overallScore ?? 'n/a'}
                  </span>
                  <span className="text-slate-500 text-lg"> / 100</span>
                </div>
              </div>

              {/* Technical/web quality and career presentation are weighted
                  equally, so SEO and accessibility cannot dominate the score
                  of what is fundamentally a career portfolio. */}
              <p className="text-[11px] uppercase tracking-wider text-slate-500 mb-4">
                Technical &amp; web quality
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-6 justify-items-center">
                <ScoreRing
                  score={result.uxScore}
                  label="Structure"
                  color={scoreColor(result.uxScore)}
                  title="Navigation and heading structure. Visual design is not measured — DevInsight fetches HTML only and does not render the page."
                />
                <ScoreRing score={result.accessibilityScore} label="Accessibility" color={scoreColor(result.accessibilityScore)} />
                <ScoreRing score={result.seoScore} label="SEO" color={scoreColor(result.seoScore)} />
                <ScoreRing
                  score={result.contentScore}
                  label="Content"
                  color={scoreColor(result.contentScore)}
                  title={result.contentScore === null ? 'Page text could not be extracted, so content was not scored' : undefined}
                />
              </div>

              <p className="text-[11px] uppercase tracking-wider text-slate-500 mt-7 mb-4">
                Developer career presentation
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-6 justify-items-center">
                <ScoreRing
                  score={result.careerScore}
                  label="Career Presentation"
                  color={scoreColor(result.careerScore)}
                  title={result.careerScore === null ? 'Page content could not be read, so career presentation was not evaluated' : undefined}
                />
                <div className="sm:col-span-3 col-span-1 w-full">
                  {result.careerFindings.length > 0 ? (
                    <ul className="space-y-2">
                      {result.careerFindings.map((f, i) => (
                        <li key={i} className="flex items-start gap-2.5 text-sm text-slate-300">
                          <Briefcase size={14} className="text-emerald-500 flex-shrink-0 mt-0.5" />
                          {f}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-sm text-slate-500">
                      {result.contentAvailable
                        ? 'No career-presentation observations were recorded.'
                        : 'Not evaluated — the page content could not be read.'}
                    </p>
                  )}
                </div>
              </div>

              <p className="mt-6 text-[11px] text-slate-600 text-center">
                Visual design, colour, typography and responsiveness are not evaluated —
                DevInsight fetches HTML and does not render the page.
              </p>
              {result.summary && (
                <p className="mt-4 text-slate-400 text-sm leading-relaxed border-t border-slate-800 pt-5">
                  {result.summary}
                </p>
              )}
            </div>

            {/* Client-rendered site: state the limitation instead of scoring
                an empty shell as "thin content". */}
            {!result.contentAvailable && (
              <div className="flex items-start gap-3 bg-amber-500/10 border border-amber-500/25 rounded-2xl px-5 py-4">
                <Info size={16} className="text-amber-400 flex-shrink-0 mt-0.5" />
                <div className="text-sm text-amber-200/90 leading-relaxed">
                  <p className="font-semibold text-amber-300 mb-1">Content could not be inspected</p>
                  This site renders its content with JavaScript, so only the initial HTML shell
                  was available. Content and career presentation were <strong>not</strong> scored.
                  This is a limitation of DevInsight, not a finding about your portfolio.
                </div>
              </div>
            )}

            {/* Page Metadata */}
            {result.meta && (
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
                <h3 className="text-base font-semibold text-white mb-4">Page Metadata</h3>
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                  <MetaStat icon={<FileText size={15} />} label="Word Count" value={result.meta.word_count.toLocaleString()} />
                  <MetaStat icon={<Image size={15} />} label="Images" value={result.meta.image_count} />
                  {/* Genuine gaps only — images marked decorative with alt="" are
                      correct and are counted separately, not penalised. */}
                  <MetaStat
                    icon={<Image size={15} />}
                    label="Missing Alt Text"
                    value={result.meta.images_missing_alt}
                    warn={result.meta.images_missing_alt > 0}
                  />
                  <MetaStat icon={<Image size={15} />} label="Decorative Images" value={result.meta.images_decorative} />
                  <MetaStat icon={<Link size={15} />} label="Links" value={result.meta.link_count} />
                </div>
                {result.meta.title && (
                  <div className="mt-3 flex gap-2 items-start bg-slate-800/40 rounded-xl px-4 py-3">
                    <Tag size={14} className="text-slate-500 flex-shrink-0 mt-0.5" />
                    <div>
                      <p className="text-xs text-slate-500 mb-0.5">Page Title</p>
                      <p className="text-sm text-slate-300">{result.meta.title}</p>
                    </div>
                  </div>
                )}
                <div className="mt-2 flex flex-wrap gap-2">
                  {result.meta.html_lang && (
                    <span className="bg-slate-800 border border-slate-700 text-slate-400 text-xs px-3 py-1.5 rounded-full">
                      lang="{result.meta.html_lang}"
                    </span>
                  )}
                  {result.meta.has_nav && (
                    <span className="bg-emerald-500/10 border border-emerald-500/25 text-emerald-400 text-xs px-3 py-1.5 rounded-full">
                      Has navigation
                    </span>
                  )}
                  {Object.keys(result.meta.og_tags).length > 0 && (
                    <span className="bg-blue-500/10 border border-blue-500/25 text-blue-400 text-xs px-3 py-1.5 rounded-full">
                      Open Graph tags present
                    </span>
                  )}
                </div>
              </div>
            )}

            <div className="grid md:grid-cols-2 gap-6">
              {/* Issues */}
              <Panel icon={<IssueIcon />} title="Issues Found">
                <IssueList
                  items={result.issues}
                  emptyText={result.contentAvailable
                    ? 'No issues detected from the measured page data.'
                    : 'Page content could not be read, so no content issues are being claimed.'}
                />
              </Panel>

              <Panel icon={<StrengthIcon />} title="Strengths">
                <StrengthList
                  items={result.strengths}
                  emptyText="No strengths could be established from the available evidence."
                />
              </Panel>
            </div>

            <Panel icon={<RecommendationIcon />} title="Recommendations">
              <RecommendationList
                items={result.suggestions}
                emptyText="No significant issue detected for this portfolio."
              />
            </Panel>

            <EvidenceNotes notes={result.evidenceNotes} />
          </motion.div>
        )}
      </AnimatePresence>
      </div>
    </AppShell>
  );
}
