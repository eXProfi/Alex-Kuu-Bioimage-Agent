/**
 * A question handed from another tab (Home "Need help?") to the Assistant
 * composer. Not persisted: it is taken when the Assistant tab mounts and cleared.
 */

import { create } from 'zustand';

interface AssistantDraft {
  draft: string | null;
  setDraft: (text: string | null) => void;
}

export const useAssistantDraft = create<AssistantDraft>((set) => ({
  draft: null,
  setDraft: (draft) => set({ draft }),
}));
