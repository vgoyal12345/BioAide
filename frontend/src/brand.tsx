// Brand pieces: the sound-wave mark and the audiogram drawing used on the public page.

export function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg className="mark" width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <circle cx="9" cy="16" r="3.2" fill="currentColor" />
      <path d="M15 9.5a9.2 9.2 0 0 1 0 13" fill="none" stroke="var(--left)" strokeWidth="2.6" strokeLinecap="round" />
      <path d="M20 5.5a14.8 14.8 0 0 1 0 21" fill="none" stroke="var(--right)" strokeWidth="2.6" strokeLinecap="round" />
    </svg>
  );
}

export function Wordmark({ sub }: { sub?: string }) {
  return (
    <span className="wordmark">
      <Mark />
      <span>
        <b>BioAide</b>
        {sub && <small>{sub}</small>}
      </span>
    </span>
  );
}

// An audiogram is the chart a hearing test produces: pitch across, loudness down.
// By convention the right ear is drawn with red circles and the left with blue crosses.
const FREQS = ["250", "500", "1k", "2k", "4k", "8k"];
const RIGHT = [20, 25, 35, 50, 60, 65];
const LEFT = [15, 20, 25, 40, 55, 70];
const X0 = 70, X1 = 500, Y0 = 40, Y1 = 300;
const px = (i: number) => X0 + (i * (X1 - X0)) / (FREQS.length - 1);
const py = (db: number) => Y0 + (db / 100) * (Y1 - Y0);
const line = (v: number[]) => v.map((d, i) => `${i ? "L" : "M"}${px(i)} ${py(d)}`).join(" ");

export function Audiogram() {
  return (
    <figure className="audiogram">
      <svg viewBox="0 0 540 350" role="img" aria-label="Example audiogram showing hearing levels for the right and left ear">
        <rect x={X0} y={py(0)} width={X1 - X0} height={py(25) - py(0)} className="normal-band" />
        {[0, 20, 40, 60, 80, 100].map((d) => (
          <g key={d}>
            <line x1={X0} x2={X1} y1={py(d)} y2={py(d)} className="gridline" />
            <text x={X0 - 12} y={py(d) + 4} textAnchor="end">{d}</text>
          </g>
        ))}
        {FREQS.map((f, i) => (
          <g key={f}>
            <line x1={px(i)} x2={px(i)} y1={Y0} y2={Y1} className="gridline" />
            <text x={px(i)} y={Y1 + 24} textAnchor="middle">{f}</text>
          </g>
        ))}
        <text x={X0} y={22} className="axis">Quieter sounds heard</text>
        <text x={X1} y={Y1 + 44} textAnchor="end" className="axis">Pitch (Hz)</text>
        <path d={line(RIGHT)} className="trace right" pathLength={1} />
        <path d={line(LEFT)} className="trace left" pathLength={1} />
        {RIGHT.map((d, i) => (
          <circle key={i} cx={px(i)} cy={py(d)} r="7" className="pt right" style={{ animationDelay: `${0.5 + i * 0.12}s` }} />
        ))}
        {LEFT.map((d, i) => (
          <path key={i} d={`M${px(i) - 6} ${py(d) - 6}l12 12m0-12l-12 12`} className="pt left" style={{ animationDelay: `${0.7 + i * 0.12}s` }} />
        ))}
      </svg>
      <figcaption>
        An audiogram, the chart from a hearing test. <span className="key right">Circles</span> are the right ear,{" "}
        <span className="key left">crosses</span> the left. The shaded band is normal hearing.
      </figcaption>
    </figure>
  );
}
