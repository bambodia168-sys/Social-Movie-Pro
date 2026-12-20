// Acoustic identifiers remain stored for grouping, not presented as character names.
export function characterLabel(row, voices) {
  const name = row.speaker || '';
  if (/^(Auto\s|SPEAKER_\d|Suggested group)/i.test(name)) {
    return voices[row.voice]?.label || 'Unassigned character';
  }
  return name || voices[row.voice]?.label || 'Unassigned character';
}
