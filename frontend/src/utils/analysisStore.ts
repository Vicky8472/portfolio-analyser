/**
 * Session-scoped cache of the three analyses.
 *
 * Everything read back out is normalised, because a page must never crash on a
 * partial response — or on a result shape stored by an older build that is
 * still sitting in a returning visitor's sessionStorage.
 */

import {
  asArray,
  asRecommendations,
  asScore,
  type GitHubResult,
  type KeywordSuggestion,
  type PortfolioResult,
  type Recommendation,
  type RepoHighlight,
  type ResumeResult,
  type Rewrite,
  type SkillToLearn,
} from '../types';

export type StoredGitHub = GitHubResult & { savedAt: number };
export type StoredResume = ResumeResult & { savedAt: number };
export type StoredPortfolio = PortfolioResult & { savedAt: number };

const KEYS = { github: 'ds_github', resume: 'ds_resume', portfolio: 'ds_portfolio' };

function readRaw(key: string): Record<string, unknown> | null {
  try {
    const parsed = JSON.parse(sessionStorage.getItem(key) || 'null');
    return parsed && typeof parsed === 'object' ? (parsed as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

function write(key: string, data: object) {
  try {
    sessionStorage.setItem(key, JSON.stringify({ ...data, savedAt: Date.now() }));
  } catch {
    // Storage can be unavailable (private mode, quota). Losing the cache is
    // acceptable; failing the analysis is not.
  }
}

const str = (v: unknown): string => (typeof v === 'string' ? v : '');
const strings = (v: unknown): string[] => asArray<unknown>(v).filter((x): x is string => typeof x === 'string');

export const saveGitHub = (d: GitHubResult) => write(KEYS.github, d);
export const saveResume = (d: ResumeResult) => write(KEYS.resume, d);
export const savePortfolio = (d: PortfolioResult) => write(KEYS.portfolio, d);

export function loadGitHub(): StoredGitHub | null {
  const r = readRaw(KEYS.github);
  if (!r) return null;
  return {
    overallScore: asScore(r.overallScore),
    profileScore: asScore(r.profileScore),
    repositoryScore: asScore(r.repositoryScore),
    documentationScore: asScore(r.documentationScore),
    diversityScore: asScore(r.diversityScore),
    summary: str(r.summary),
    strengths: strings(r.strengths),
    suggestions: asRecommendations(r.suggestions),
    topRepos: asArray<RepoHighlight>(r.topRepos),
    evidenceNotes: strings(r.evidenceNotes),
    username: str(r.username),
    name: str(r.name),
    avatarUrl: str(r.avatarUrl),
    bio: str(r.bio),
    publicRepos: typeof r.publicRepos === 'number' ? r.publicRepos : 0,
    followers: typeof r.followers === 'number' ? r.followers : 0,
    languages: (r.languages && typeof r.languages === 'object' ? r.languages : {}) as Record<string, number>,
    languageUnit: r.languageUnit === 'repositories' ? 'repositories' : 'bytes',
    analyzedRepoCount: typeof r.analyzedRepoCount === 'number' ? r.analyzedRepoCount : 0,
    totalRepoCount: typeof r.totalRepoCount === 'number' ? r.totalRepoCount : 0,
    savedAt: typeof r.savedAt === 'number' ? r.savedAt : Date.now(),
  };
}

export function loadResume(): StoredResume | null {
  const r = readRaw(KEYS.resume);
  if (!r) return null;
  return {
    overallScore: asScore(r.overallScore),
    atsScore: asScore(r.atsScore),
    atsScoreLabel: str(r.atsScoreLabel) || 'ATS Content / Parseability',
    readabilityScore: asScore(r.readabilityScore),
    technicalScore: asScore(r.technicalScore),
    grammarScore: asScore(r.grammarScore),
    jdCoverageScore: asScore(r.jdCoverageScore),
    summary: str(r.summary),
    strengths: strings(r.strengths),
    improvements: asRecommendations(r.improvements),
    rewrites: asArray<Rewrite>(r.rewrites),
    missingKeywords: strings(r.missingKeywords),
    keywordSuggestions: asArray<KeywordSuggestion>(r.keywordSuggestions),
    skillsToConsiderLearning: asArray<SkillToLearn>(r.skillsToConsiderLearning),
    evidenceNotes: strings(r.evidenceNotes),
    detectedSections: strings(r.detectedSections),
    notDetectedSections: strings(r.notDetectedSections),
    targetRole: typeof r.targetRole === 'string' ? r.targetRole : null,
    hasJobDescription: Boolean(r.hasJobDescription),
    filename: str(r.filename),
    savedAt: typeof r.savedAt === 'number' ? r.savedAt : Date.now(),
  };
}

export function loadPortfolio(): StoredPortfolio | null {
  const r = readRaw(KEYS.portfolio);
  if (!r) return null;
  const meta = (r.meta && typeof r.meta === 'object' ? r.meta : {}) as Record<string, unknown>;
  return {
    overallScore: asScore(r.overallScore),
    uxScore: asScore(r.uxScore),
    accessibilityScore: asScore(r.accessibilityScore),
    seoScore: asScore(r.seoScore),
    contentScore: asScore(r.contentScore),
    technicalScore: asScore(r.technicalScore),
    careerScore: asScore(r.careerScore),
    careerFindings: strings(r.careerFindings),
    summary: str(r.summary),
    strengths: strings(r.strengths),
    issues: strings(r.issues),
    suggestions: asRecommendations(r.suggestions),
    evidenceNotes: strings(r.evidenceNotes),
    contentAvailable: r.contentAvailable !== false,
    url: str(r.url),
    meta: {
      title: str(meta.title),
      word_count: typeof meta.word_count === 'number' ? meta.word_count : 0,
      image_count: typeof meta.image_count === 'number' ? meta.image_count : 0,
      images_missing_alt: typeof meta.images_missing_alt === 'number' ? meta.images_missing_alt : 0,
      images_decorative: typeof meta.images_decorative === 'number' ? meta.images_decorative : 0,
      has_nav: Boolean(meta.has_nav),
      html_lang: str(meta.html_lang),
      og_tags: (meta.og_tags && typeof meta.og_tags === 'object' ? meta.og_tags : {}) as Record<string, string>,
      link_count: typeof meta.link_count === 'number' ? meta.link_count : 0,
      profile_links: (meta.profile_links && typeof meta.profile_links === 'object' ? meta.profile_links : {}) as Record<string, string[]>,
      spa_shell: Boolean(meta.spa_shell),
    },
    savedAt: typeof r.savedAt === 'number' ? r.savedAt : Date.now(),
  };
}

/** All recommendations across modules, ordered by real priority. */
export type PriorityAction = Recommendation & { module: string; color: string };

export function collectActions(
  gh: StoredGitHub | null,
  re: StoredResume | null,
  po: StoredPortfolio | null,
): PriorityAction[] {
  const actions: PriorityAction[] = [
    ...gh?.suggestions.map(s => ({ ...s, module: 'GitHub', color: 'violet' })) ?? [],
    ...re?.improvements.map(s => ({ ...s, module: 'Resume', color: 'blue' })) ?? [],
    ...po?.suggestions.map(s => ({ ...s, module: 'Portfolio', color: 'emerald' })) ?? [],
  ];

  const rank = { high: 0, medium: 1, low: 2 } as const;
  return actions.sort((a, b) => {
    const byPriority = rank[a.priority] - rank[b.priority];
    if (byPriority !== 0) return byPriority;
    // Tie-break toward advice that is unconditionally applicable.
    return Number(a.conditional) - Number(b.conditional);
  });
}

export function timeAgo(ts: number): string {
  const diff = Math.floor((Date.now() - ts) / 1000);
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}
