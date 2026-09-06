/**
 * Shared API contract.
 *
 * This file is now the single source of truth for analyzer response shapes —
 * previously it was unused and had drifted out of sync with the backend.
 *
 * `null` on a score means NOT MEASURED (the evidence needed was unavailable).
 * It is never rendered as 0; see ScoreRing.
 */

export type Priority = 'high' | 'medium' | 'low';

/** Evidence -> analysis -> recommendation. */
export interface Recommendation {
  issue: string;
  recommendation: string;
  reason: string;
  priority: Priority;
  /** True when the advice depends on a fact the analyzer could not verify. */
  conditional: boolean;
}

export interface RepoHighlight {
  name: string;
  description: string;
  impact: string;
  actualDescription: string;
  url: string;
  language: string;
  stars: number;
  hasReadme: boolean | null;
}

export interface GitHubResult {
  overallScore: number | null;
  profileScore: number | null;
  repositoryScore: number | null;
  documentationScore: number | null;
  diversityScore: number | null;
  summary: string;
  strengths: string[];
  suggestions: Recommendation[];
  topRepos: RepoHighlight[];
  evidenceNotes: string[];
  username: string;
  name: string;
  avatarUrl: string;
  bio: string;
  publicRepos: number;
  followers: number;
  languages: Record<string, number>;
  /** 'bytes' when GitHub's /languages data was available, else 'repositories'. */
  languageUnit: 'bytes' | 'repositories';
  analyzedRepoCount: number;
  totalRepoCount: number;
}

export interface Rewrite {
  section: string;
  /** Verified verbatim against the source resume by the backend. */
  before: string;
  after: string;
}

export interface KeywordSuggestion {
  term: string;
  reason: string;
  conditional: boolean;
}

export interface SkillToLearn {
  skill: string;
  reason: string;
}

export interface ResumeResult {
  overallScore: number | null;
  atsScore: number | null;
  atsScoreLabel: string;
  readabilityScore: number | null;
  technicalScore: number | null;
  grammarScore: number | null;
  jdCoverageScore: number | null;
  summary: string;
  strengths: string[];
  improvements: Recommendation[];
  rewrites: Rewrite[];
  /** Only populated when a job description was supplied; verified in code. */
  missingKeywords: string[];
  keywordSuggestions: KeywordSuggestion[];
  /** Only populated when a target role or job description was supplied. */
  skillsToConsiderLearning: SkillToLearn[];
  evidenceNotes: string[];
  detectedSections: string[];
  notDetectedSections: string[];
  targetRole: string | null;
  hasJobDescription: boolean;
  filename: string;
}

export interface PortfolioMeta {
  title: string;
  word_count: number;
  image_count: number;
  /** Genuine gaps only: alt attribute absent, or whitespace-only. */
  images_missing_alt: number;
  /** Images correctly marked decorative with alt="". Not a gap. */
  images_decorative: number;
  has_nav: boolean;
  html_lang: string;
  og_tags: Record<string, string>;
  link_count: number;
  profile_links: Record<string, string[]>;
  spa_shell: boolean;
}

export interface PortfolioResult {
  overallScore: number | null;
  uxScore: number | null;
  accessibilityScore: number | null;
  seoScore: number | null;
  contentScore: number | null;
  technicalScore: number | null;
  careerScore: number | null;
  careerFindings: string[];
  summary: string;
  strengths: string[];
  issues: string[];
  suggestions: Recommendation[];
  evidenceNotes: string[];
  contentAvailable: boolean;
  url: string;
  meta: PortfolioMeta;
}

export interface ScoringConfig {
  weights: { github: number; resume: number; portfolio: number };
  labels: { minScore: number; label: string }[];
}

export interface User {
  id: string;
  email: string;
}

// ── Defensive normalisers ────────────────────────────────────────────────
// A partial or malformed analyzer response must never crash a page.

export const asArray = <T,>(v: unknown): T[] => (Array.isArray(v) ? (v as T[]) : []);

export const asScore = (v: unknown): number | null =>
  typeof v === 'number' && Number.isFinite(v) ? v : null;

/** Accepts both the structured shape and the legacy `string[]` form that may
 *  still be sitting in a returning visitor's sessionStorage. */
export function asRecommendations(v: unknown): Recommendation[] {
  return asArray<unknown>(v)
    .map((item): Recommendation | null => {
      if (typeof item === 'string') {
        return item.trim()
          ? { issue: '', recommendation: item, reason: '', priority: 'medium', conditional: false }
          : null;
      }
      if (item && typeof item === 'object') {
        const o = item as Partial<Recommendation>;
        if (!o.recommendation) return null;
        return {
          issue: o.issue ?? '',
          recommendation: o.recommendation,
          reason: o.reason ?? '',
          priority: o.priority ?? 'medium',
          conditional: Boolean(o.conditional),
        };
      }
      return null;
    })
    .filter((x): x is Recommendation => x !== null);
}

export const PRIORITY_RANK: Record<Priority, number> = { high: 0, medium: 1, low: 2 };
