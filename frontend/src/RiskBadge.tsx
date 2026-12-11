import React from 'react';

export default function RiskBadge({id}: {id?: number}) {
  if (!Number.isSafeInteger(id) || !id || id < 1) return null;
  const hue = (id * 137.508) % 360;
  const code = `R-${String(id).padStart(3, '0')}`;
  return <span className="risk-code" style={{backgroundColor:`hsl(${hue} 65% 92%)`, color:`hsl(${hue} 65% 25%)`, borderColor:`hsl(${hue} 48% 72%)`}} aria-label={`Tracked task code ${code}`}>{code}</span>;
}
