// Acoustic identifiers remain stored for grouping, not presented as character names.
export function characterLabel(row, voices) {
  const name = row.speaker || '';
  if (/^(Auto\s|SPEAKER_\d|Suggested group)/i.test(name)) {
    return voices[row.voice]?.label || 'Unassigned character';
  }
  return name || voices[row.voice]?.label || 'Unassigned character';
}

// Keep the same group label in the dialogue table and Cast inspector.
export function characterGroupLabel(speaker='') {
  const uncertain = speaker.match(/Uncertain (\d+)$/i);
  if (uncertain) return 'Uncertain line '+uncertain[1];
  const group = speaker.match(/Speaker (\d+)$/i);
  return group ? 'Group '+group[1] : '';
}
