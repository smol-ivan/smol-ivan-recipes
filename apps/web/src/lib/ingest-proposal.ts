/**
 * The AI proposal travels from /admin/ingesta to /admin/editar in sessionStorage: it is not
 * saved anywhere else, and it goes away with the tab.
 */
import type { IngestProposal } from '../types/recipe';

const KEY = 'ingest-proposal';

export function stashProposal(proposal: IngestProposal): void {
  sessionStorage.setItem(KEY, JSON.stringify(proposal));
}

export function takeProposal(): IngestProposal | null {
  const raw = sessionStorage.getItem(KEY);
  if (raw === null) return null;
  try {
    return JSON.parse(raw) as IngestProposal;
  } catch {
    return null;
  }
}

export function dropProposal(): void {
  sessionStorage.removeItem(KEY);
}
