import { motion } from 'framer-motion';

interface Props {
  /** null means "not measured" — rendered as n/a, never as a zero score. */
  score: number | null;
  label: string;
  color: string;
  size?: number;
  strokeWidth?: number;
  /** Shown on hover, e.g. why a score could not be measured. */
  title?: string;
}

export default function ScoreRing({ score, label, color, size = 90, strokeWidth = 6, title }: Props) {
  const measured = typeof score === 'number' && Number.isFinite(score);
  const r = (size - strokeWidth * 2) / 2;
  const cx = size / 2;
  const circumference = 2 * Math.PI * r;
  const offset = measured ? circumference - (score / 100) * circumference : circumference;
  const stroke = measured ? color : '#334155';

  return (
    <div className="flex flex-col items-center gap-2" title={title ?? (measured ? undefined : 'Not measured — the evidence needed for this score was unavailable')}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
        <circle cx={cx} cy={cx} r={r} stroke="#1e293b" strokeWidth={strokeWidth} fill="none" />
        <motion.circle
          cx={cx} cy={cx} r={r}
          stroke={stroke}
          strokeWidth={strokeWidth}
          fill="none"
          strokeDasharray={circumference}
          initial={{ strokeDashoffset: circumference }}
          animate={{ strokeDashoffset: offset }}
          transition={{ duration: 1.4, ease: 'easeOut' }}
          strokeLinecap="round"
          transform={`rotate(-90 ${cx} ${cx})`}
        />
        <text
          x={cx} y={cx + 1}
          textAnchor="middle"
          dominantBaseline="middle"
          fill={measured ? 'white' : '#64748b'}
          fontSize={size * (measured ? 0.22 : 0.16)}
          fontWeight="700"
          fontFamily="system-ui, sans-serif"
        >
          {measured ? score : 'n/a'}
        </text>
      </svg>
      <span className="text-xs text-slate-400 font-medium text-center leading-tight">{label}</span>
    </div>
  );
}
