/** Ouverture de la saisie rapide depuis n'importe quel écran (états vides, tableau de bord…) */
export const OPEN_QUICK_ADD_EVENT = 'aura-open-quick-add';
export const openQuickAdd = () => window.dispatchEvent(new CustomEvent(OPEN_QUICK_ADD_EVENT));
