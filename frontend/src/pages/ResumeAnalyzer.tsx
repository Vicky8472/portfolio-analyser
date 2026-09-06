import { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { FileText, AlertCircle, ArrowRight, ChevronDown } from 'lucide-react';
import AppShell from '../components/AppShell';
import ScoreRing from '../components/ScoreRing';
import UploadZone from '../components/UploadZone';
import {
  EvidenceNotes, Panel, RecommendationIcon, RecommendationList, StrengthIcon, StrengthList,
} from '../components/Findings';
import { api } from '../services/api';
import { saveResume, loadResume } from '../utils/analysisStore';
import type { ResumeResult } from '../types';

const LOADING_STEPS = [
  'Reading your resume…',
  'Checking ATS compatibility…',
  'Analysing content & keywords…',
  'Generating AI suggestions…',
];

function scoreColor(s: number | null) {
  if (s === null) return '#334155';
  if (s >= 75) return '#34d399';
  if (s >= 50) return '#60a5fa';
  if (s >= 25) return '#f59e0b';
  return '#f87171';
}

export default function ResumeAnalyzer() {
  const [searchParams] = useSearchParams();
  const forceReanalyze = searchParams.get('reanalyze') === '1';
  const stored = !forceReanalyze ? loadResume() : null;

  const [file, setFile] = useState<File | null>(null);
  const [status, setStatus] = useState<'idle' | 'loading' | 'success' | 'error'>(stored ? 'success' : 'idle');
  const [result, setResult] = useState<ResumeResult | null>(stored);
  const [error, setError] = useState('');
  const [step, setStep] = useState(0);
  // Optional targeting. Without these the backend will not call any keyword
  // objectively "missing" — there is no standard to be missing against.
  const [targetRole, setTargetRole] = useState('');
  const [jobDescription, setJobDescription] = useState('');
  const [showTargeting, setShowTargeting] = useState(false);

  useEffect(() => {
    if (status !== 'loading') return;
    setStep(0);
    const timers = LOADING_STEPS.map((_, i) => setTimeout(() => setStep(i), i * 1200));
    return () => timers.forEach(clearTimeout);
  }, [status]);

  const handleAnalyse = async () => {
    if (!file) return;
    setStatus('loading');
    setError('');
    setResult(null);
    try {
      const data = await api.analyzeResume(file, { targetRole, jobDescription }) as ResumeResult;
      saveResume(data);
      setResult(loadResume() ?? data);
      setStatus('success');
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Analysis failed. Please try again.');
      setStatus('error');
    }
  };

  const isIdle = status === 'idle' && !file;

  return (
    <AppShell>
      <div className={isIdle ? 'max-w-5xl mx-auto min-h-[calc(100vh-14rem)] flex flex-col justify-center pt-16' : 'max-w-5xl mx-auto'}>
        {/* Header */}
        <div className={isIdle ? 'mb-6 text-center' : 'mb-8 text-center'}>
          <div className={isIdle ? 'flex flex-col items-center gap-3 mb-2' : 'flex flex-col items-center gap-3 mb-2'}>
            <div className={isIdle ? 'w-14 h-14 rounded-2xl bg-blue-500/10 border border-blue-500/20 flex items-center justify-center' : 'w-10 h-10 rounded-xl bg-blue-500/10 border border-blue-500/20 flex items-center justify-center'}>
              <FileText size={isIdle ? 26 : 20} className="text-blue-400" />
            </div>
            <div>
              <h1 className={isIdle ? 'text-3xl font-bold text-white' : 'text-2xl font-bold text-white'}>Resume Analyzer</h1>
              <p className={isIdle ? 'text-slate-400 text-base mt-1' : 'text-slate-400 text-sm'}>Parseability scoring, evidence-based keyword gaps and fact-preserving rewrites</p>
            </div>
          </div>
        </div>

        {/* Upload */}
        <div className="max-w-2xl mb-8 mx-auto w-full">
          <UploadZone
            onFile={setFile}
            file={file}
            onClear={() => { setFile(null); setResult(null); setStatus('idle'); }}
            disabled={status === 'loading'}
          />
          {file && status !== 'loading' && status !== 'success' && (
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
              {/* Optional targeting. Collapsed by default so the default flow
                  is unchanged; supplying it is what unlocks real keyword gaps. */}
              <button
                type="button"
                onClick={() => setShowTargeting(v => !v)}
                className="mt-4 w-full flex items-center justify-between text-left bg-slate-900 border border-slate-800 rounded-xl px-4 py-3 hover:border-slate-700 transition-colors"
              >
                <span className="text-sm text-slate-300">
                  Target a specific role <span className="text-slate-500">(optional)</span>
                </span>
                <ChevronDown
                  size={16}
                  className={`text-slate-500 transition-transform ${showTargeting ? 'rotate-180' : ''}`}
                />
              </button>

              {showTargeting && (
                <div className="mt-3 space-y-3 bg-slate-900 border border-slate-800 rounded-xl p-4">
                  <p className="text-xs text-slate-500 leading-relaxed">
                    Without a target role or job description, DevInsight will not label any
                    keyword as “missing” — there would be nothing to be missing against. Add a
                    job description to get a real, evidence-based gap analysis.
                  </p>
                  <input
                    type="text"
                    value={targetRole}
                    onChange={(e) => setTargetRole(e.target.value)}
                    placeholder="Target role, e.g. Backend Engineer"
                    className="w-full bg-slate-950 border border-slate-700 text-white placeholder-slate-600 rounded-lg py-2.5 px-3 text-sm focus:outline-none focus:border-violet-500 transition-colors"
                  />
                  <textarea
                    value={jobDescription}
                    onChange={(e) => setJobDescription(e.target.value)}
                    placeholder="Paste the job description here (optional)"
                    rows={5}
                    className="w-full bg-slate-950 border border-slate-700 text-white placeholder-slate-600 rounded-lg py-2.5 px-3 text-sm focus:outline-none focus:border-violet-500 transition-colors resize-y"
                  />
                </div>
              )}

              <button
                onClick={handleAnalyse}
                className="mt-4 w-full bg-violet-600 hover:bg-violet-500 text-white font-semibold py-3 rounded-xl transition-colors flex items-center justify-center gap-2"
              >
                Analyse Resume <ArrowRight size={16} />
              </button>
            </motion.div>
          )}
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
              <div className="w-8 h-8 border-2 border-slate-700 border-t-violet-500 rounded-full animate-spin flex-shrink-0" />
              <span className="text-white font-medium truncate">Analysing {file?.name}</span>
            </div>
            <div className="space-y-3">
              {LOADING_STEPS.map((s, i) => (
                <div key={s} className="flex items-center gap-3">
                  <div className={`w-5 h-5 rounded-full border flex items-center justify-center flex-shrink-0 transition-all duration-300 ${
                    i < step ? 'bg-emerald-500 border-emerald-500' :
                    i === step ? 'border-violet-500 bg-violet-500/20' :
                    'border-slate-700'
                  }`}>
                    {i < step && (
                      <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
                        <path d="M2 5L4 7L8 3" stroke="white" strokeWidth="1.5" strokeLinecap="round" />
                      </svg>
                    )}
                    {i === step && <div className="w-2 h-2 bg-violet-400 rounded-full animate-pulse" />}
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
                  <p className="text-slate-500 text-xs mt-0.5 truncate">{result.filename}</p>
                </div>
                <div className="text-right flex-shrink-0">
                  <span className="text-3xl font-black" style={{ color: scoreColor(result.overallScore) }}>
                    {result.overallScore ?? 'n/a'}
                  </span>
                  <span className="text-slate-500 text-lg"> / 100</span>
                </div>
              </div>
              <div className={`grid grid-cols-2 gap-6 justify-items-center ${result.hasJobDescription ? 'sm:grid-cols-5' : 'sm:grid-cols-4'}`}>
                <ScoreRing
                  score={result.atsScore}
                  label="ATS Content"
                  color={scoreColor(result.atsScore)}
                  title="Text extractability, findable contact details and recognisable section headings. Does not measure fonts, columns or any specific ATS vendor's behaviour."
                />
                <ScoreRing score={result.technicalScore} label="Technical" color={scoreColor(result.technicalScore)} />
                <ScoreRing score={result.readabilityScore} label="Readability" color={scoreColor(result.readabilityScore)} />
                <ScoreRing
                  score={result.grammarScore}
                  label="Grammar"
                  color={scoreColor(result.grammarScore)}
                  title={result.grammarScore === null ? 'No concrete language issues could be identified, so no grammar score was claimed' : undefined}
                />
                {result.hasJobDescription && (
                  <ScoreRing score={result.jdCoverageScore} label="JD Coverage" color={scoreColor(result.jdCoverageScore)} />
                )}
              </div>
              <p className="mt-5 text-[11px] text-slate-600 text-center">
                “{result.atsScoreLabel}” measures parseable content only — not visual layout,
                fonts or columns.
              </p>
              {result.notDetectedSections.length > 0 && (
                <p className="mt-2 text-[11px] text-slate-600 text-center">
                  Sections not detected: {result.notDetectedSections.join(', ')}. They may still
                  exist under non-standard headings.
                </p>
              )}
              {result.summary && (
                <p className="mt-4 text-slate-400 text-sm leading-relaxed border-t border-slate-800 pt-5">
                  {result.summary}
                </p>
              )}
            </div>

            <div className="grid md:grid-cols-2 gap-6">
              <Panel icon={<RecommendationIcon />} title="Recommendations">
                <RecommendationList
                  items={result.improvements}
                  emptyText="No significant issue detected in this resume."
                />
              </Panel>

              <Panel icon={<StrengthIcon />} title="Strengths">
                <StrengthList
                  items={result.strengths}
                  emptyText="No strengths could be established from the extracted text."
                />
              </Panel>
            </div>

            {/* Three distinct concepts, deliberately never merged:
                1. terms the job description asks for and the resume lacks
                2. terms worth surfacing IF the experience is real
                3. genuine skill gaps, only shown when a target exists       */}
            {result.missingKeywords.length > 0 && (
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
                <h3 className="text-base font-semibold text-white mb-1">
                  Job description terms not found in your resume
                </h3>
                <p className="text-xs text-slate-500 mb-4">
                  Checked literally against your resume text. This says the term is absent from
                  the document — not that you lack the skill.
                </p>
                <div className="flex flex-wrap gap-2">
                  {result.missingKeywords.map((kw, i) => (
                    <motion.span
                      key={i}
                      initial={{ opacity: 0, scale: 0.9 }}
                      animate={{ opacity: 1, scale: 1 }}
                      transition={{ delay: i * 0.05 }}
                      className="bg-red-500/10 border border-red-500/25 text-red-400 text-xs px-3 py-1.5 rounded-full"
                    >
                      {kw}
                    </motion.span>
                  ))}
                </div>
              </div>
            )}

            {result.keywordSuggestions.length > 0 && (
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
                <h3 className="text-base font-semibold text-white mb-1">Keyword suggestions</h3>
                <p className="text-xs text-slate-500 mb-4">
                  Terms that could strengthen your resume <span className="text-amber-400/80">if
                  they reflect work you have actually done</span>. Never add something you cannot
                  speak to in an interview.
                </p>
                <ul className="space-y-2.5">
                  {result.keywordSuggestions.map((k, i) => (
                    <li key={i} className="flex items-start gap-3 text-sm">
                      <span className="bg-amber-500/10 border border-amber-500/25 text-amber-300 text-xs px-2.5 py-1 rounded-full flex-shrink-0">
                        {k.term}
                      </span>
                      {k.reason && <span className="text-slate-400 text-xs mt-1">{k.reason}</span>}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {result.skillsToConsiderLearning.length > 0 && (
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
                <h3 className="text-base font-semibold text-white mb-1">Skills worth learning</h3>
                <p className="text-xs text-slate-500 mb-4">
                  Based on {result.targetRole ? `your target role (${result.targetRole})` : 'the job description you supplied'}.
                  These are learning suggestions — do not add them to your resume until you have
                  the experience.
                </p>
                <ul className="space-y-2.5">
                  {result.skillsToConsiderLearning.map((s, i) => (
                    <li key={i} className="flex items-start gap-3 text-sm">
                      <span className="bg-blue-500/10 border border-blue-500/25 text-blue-300 text-xs px-2.5 py-1 rounded-full flex-shrink-0">
                        {s.skill}
                      </span>
                      {s.reason && <span className="text-slate-400 text-xs mt-1">{s.reason}</span>}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Before / After rewrites. Every "before" was verified verbatim
                against the uploaded file, and any rewrite that introduced a
                number absent from the source was discarded server-side. */}
            {result.rewrites.length > 0 && (
              <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
                <h3 className="text-base font-semibold text-white mb-1">Rewrite Suggestions</h3>
                <p className="text-xs text-slate-500 mb-5">
                  Wording only. Every “before” is quoted verbatim from your file, and rewrites
                  that invented facts or numbers were rejected automatically.
                </p>
                <div className="space-y-5">
                  {result.rewrites.map((s, i) => (
                    <motion.div
                      key={i}
                      initial={{ opacity: 0, y: 10 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ delay: i * 0.1 }}
                      className="border border-slate-800 rounded-xl overflow-hidden"
                    >
                      <div className="bg-slate-800/50 px-4 py-2 border-b border-slate-800">
                        <span className="text-xs font-medium text-slate-400 uppercase tracking-wider">{s.section}</span>
                      </div>
                      <div className="grid sm:grid-cols-2 divide-y sm:divide-y-0 sm:divide-x divide-slate-800">
                        <div className="p-4">
                          <p className="text-xs text-red-400 font-medium mb-2 uppercase tracking-wider">Before</p>
                          <p className="text-sm text-slate-400 leading-relaxed">{s.before}</p>
                        </div>
                        <div className="p-4">
                          <p className="text-xs text-emerald-400 font-medium mb-2 uppercase tracking-wider">After</p>
                          <p className="text-sm text-slate-200 leading-relaxed">{s.after}</p>
                        </div>
                      </div>
                    </motion.div>
                  ))}
                </div>
              </div>
            )}

            <EvidenceNotes notes={result.evidenceNotes} />
          </motion.div>
        )}
      </AnimatePresence>
      </div>
    </AppShell>
  );
}
