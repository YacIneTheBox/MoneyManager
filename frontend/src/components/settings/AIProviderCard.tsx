import React, { useEffect, useMemo, useState } from 'react';
import { useBudget } from '../../context/BudgetContext';
import { api } from '../../services/api';
import { AIConfig, AIProvider, AITestResponse } from '../../types';
import { AlertTriangle, CheckCircle2, Cloud, HardDrive, ListRestart, Plug, Save, XCircle } from 'lucide-react';

const inputClass =
  'w-full bg-obsidian-950 border border-obsidian-750 rounded-xl px-3.5 py-2.5 text-white font-mono outline-none focus:border-gold-400';

export const AIProviderCard: React.FC = () => {
  const { showNotification } = useBudget();

  const [config, setConfig] = useState<AIConfig | null>(null);
  const [provider, setProvider] = useState<AIProvider>('ollama');
  const [baseUrl, setBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [textModel, setTextModel] = useState('');
  const [visionModel, setVisionModel] = useState('');
  const [models, setModels] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [testResult, setTestResult] = useState<AITestResponse | null>(null);

  const applyConfig = (cfg: AIConfig) => {
    setConfig(cfg);
    setProvider(cfg.provider);
    setBaseUrl(cfg.api_base_url || '');
    setTextModel(cfg.text_model || '');
    setVisionModel(cfg.vision_model || '');
    setApiKey('');
  };

  useEffect(() => {
    api
      .getAIConfig()
      .then(applyConfig)
      .catch((err) => showNotification(err instanceof Error ? err.message : 'Erreur de chargement IA', 'error'));
  }, [showNotification]);

  const preset = useMemo(
    () => config?.presets.find((p) => p.id === provider),
    [config, provider],
  );
  const isCloud = provider !== 'ollama';
  const isSavedProvider = config?.provider === provider;

  const handleSelectProvider = (id: AIProvider) => {
    setProvider(id);
    setModels([]);
    setTestResult(null);
    if (id !== config?.provider) {
      setTextModel('');
      setVisionModel('');
      setBaseUrl('');
      setApiKey('');
    } else if (config) {
      applyConfig(config);
    }
  };

  const handleSave = async (e?: React.FormEvent): Promise<boolean> => {
    e?.preventDefault();
    try {
      setBusy(true);
      const updated = await api.updateAIConfig({
        provider,
        api_base_url: provider === 'custom' ? baseUrl.trim() : null,
        text_model: isCloud ? textModel.trim() || null : null,
        vision_model: isCloud ? visionModel.trim() || null : null,
        // Changement de fournisseur : on n'envoie jamais l'ancienne clé à un autre service
        api_key: apiKey.trim() ? apiKey.trim() : isSavedProvider ? undefined : '',
      });
      applyConfig(updated);
      showNotification(`Fournisseur IA enregistré : ${preset?.label ?? provider}`, 'success');
      return true;
    } catch (err) {
      showNotification(err instanceof Error ? err.message : "Erreur d'enregistrement", 'error');
      return false;
    } finally {
      setBusy(false);
    }
  };

  const handleTest = async () => {
    if (!isSavedProvider || apiKey.trim()) {
      const saved = await handleSave();
      if (!saved) return;
    }
    try {
      setBusy(true);
      setTestResult(null);
      setTestResult(await api.testAIProvider());
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Test impossible', 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleLoadModels = async () => {
    try {
      setBusy(true);
      const list = await api.listAIModels();
      setModels(list);
      showNotification(`${list.length} modèle(s) disponible(s).`, 'info');
    } catch (err) {
      showNotification(err instanceof Error ? err.message : 'Impossible de lister les modèles', 'error');
    } finally {
      setBusy(false);
    }
  };

  if (!config) return null;

  return (
    <div className="bg-obsidian-900 rounded-2xl p-6 border border-obsidian-800 shadow-xl text-xs">
      <div className="flex items-center gap-3 border-b border-obsidian-800 pb-4 mb-6">
        <div className="w-10 h-10 rounded-xl bg-gold-400/10 border border-gold-400/20 text-gold-400 flex items-center justify-center">
          <Plug className="w-5 h-5" />
        </div>
        <div>
          <h3 className="font-bold text-base text-white">Fournisseur d'Intelligence Artificielle</h3>
          <p className="text-xs text-slate-400">
            Ollama en local pour une confidentialité totale, ou une API cloud pour les machines sans carte graphique.
          </p>
        </div>
      </div>

      <form onSubmit={handleSave} className="space-y-5">
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
          {config.presets.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => handleSelectProvider(p.id)}
              className={`p-3 rounded-xl border text-left transition ${
                provider === p.id
                  ? 'bg-gold-400/10 border-gold-400 text-white'
                  : 'bg-obsidian-950 border-obsidian-800 hover:border-obsidian-750 text-slate-300'
              }`}
            >
              <div className="flex items-center gap-1.5 font-bold">
                {p.is_local ? <HardDrive className="w-3.5 h-3.5" /> : <Cloud className="w-3.5 h-3.5" />}
                <span>{p.id === 'ollama' ? 'Ollama' : p.id === 'custom' ? 'Personnalisé' : p.label}</span>
              </div>
              <div className="text-[10px] text-slate-500 mt-1">{p.is_local ? 'Local • privé' : 'Cloud • clé API'}</div>
            </button>
          ))}
        </div>

        {!isCloud ? (
          <p className="text-slate-400 bg-obsidian-950 border border-obsidian-800 rounded-xl p-3.5">
            Les données restent sur votre machine. Les modèles Ollama se règlent dans la section
            « Intelligence Artificielle Locale » ci-dessus.
          </p>
        ) : (
          <>
            <div className="flex gap-2.5 items-start bg-amber-500/10 border border-amber-500/30 text-amber-200 rounded-xl p-3.5">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <p>
                Avec un fournisseur cloud, les libellés de vos opérations, le texte de vos relevés et vos captures
                d'écran sont envoyés à <strong>{preset?.label}</strong> pour être analysés. La clé API est stockée
                dans la base chiffrée et n'est jamais renvoyée à l'interface.
              </p>
            </div>

            {provider === 'custom' && (
              <div>
                <label className="text-slate-300 block mb-1 font-semibold">URL de l'API (compatible OpenAI)</label>
                <input
                  type="url"
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  placeholder="https://openrouter.ai/api/v1  ou  http://127.0.0.1:1234/v1"
                  className={inputClass}
                  required
                />
              </div>
            )}

            <div>
              <label className="text-slate-300 block mb-1 font-semibold">
                Clé API {provider === 'custom' && <span className="text-slate-500 font-normal">(optionnelle)</span>}
              </label>
              <input
                type="password"
                autoComplete="off"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={
                  isSavedProvider && config.has_api_key
                    ? `Clé enregistrée ${config.api_key_hint ?? ''} — laisser vide pour la conserver`
                    : 'Collez votre clé API'
                }
                className={inputClass}
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="text-slate-300 block mb-1 font-semibold">Modèle texte</label>
                <input
                  list="ai-models"
                  value={textModel}
                  onChange={(e) => setTextModel(e.target.value)}
                  placeholder={preset?.text_model || 'nom-du-modèle'}
                  className={inputClass}
                />
              </div>
              <div>
                <label className="text-slate-300 block mb-1 font-semibold">Modèle vision (captures)</label>
                <input
                  list="ai-models"
                  value={visionModel}
                  onChange={(e) => setVisionModel(e.target.value)}
                  placeholder={preset?.vision_model || textModel || 'nom-du-modèle-vision'}
                  className={inputClass}
                />
              </div>
              <datalist id="ai-models">
                {models.map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
            </div>
          </>
        )}

        {testResult && (
          <div
            className={`flex items-center gap-2 rounded-xl p-3 border ${
              testResult.ok
                ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                : 'bg-rose-500/10 border-rose-500/30 text-rose-300'
            }`}
          >
            {testResult.ok ? <CheckCircle2 className="w-4 h-4" /> : <XCircle className="w-4 h-4" />}
            <span>{testResult.detail}</span>
          </div>
        )}

        <div className="flex flex-wrap justify-end gap-2 pt-2">
          {isCloud && isSavedProvider && (
            <button
              type="button"
              onClick={handleLoadModels}
              disabled={busy}
              className="px-4 py-2.5 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-slate-200 font-bold flex items-center gap-1.5 transition disabled:opacity-50"
            >
              <ListRestart className="w-3.5 h-3.5" />
              <span>Charger les modèles</span>
            </button>
          )}
          <button
            type="button"
            onClick={handleTest}
            disabled={busy}
            className="px-4 py-2.5 rounded-xl bg-obsidian-850 hover:bg-obsidian-800 border border-obsidian-750 text-slate-200 font-bold flex items-center gap-1.5 transition disabled:opacity-50"
          >
            <Plug className="w-3.5 h-3.5" />
            <span>Tester la connexion</span>
          </button>
          <button
            type="submit"
            disabled={busy}
            className="px-5 py-2.5 rounded-xl bg-gradient-to-r from-gold-500 to-gold-400 hover:from-gold-400 hover:to-amber-300 text-obsidian-950 font-bold flex items-center gap-1.5 shadow-lg shadow-gold-500/20 transition disabled:opacity-50"
          >
            <Save className="w-3.5 h-3.5" />
            <span>{busy ? 'Patientez…' : 'Enregistrer'}</span>
          </button>
        </div>
      </form>
    </div>
  );
};
