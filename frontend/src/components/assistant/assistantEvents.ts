/** Ouverture du volet « Demander à Aura » depuis n'importe quel écran */
export const OPEN_ASSISTANT_EVENT = 'aura-open-assistant';
export const openAssistant = () => window.dispatchEvent(new CustomEvent(OPEN_ASSISTANT_EVENT));
