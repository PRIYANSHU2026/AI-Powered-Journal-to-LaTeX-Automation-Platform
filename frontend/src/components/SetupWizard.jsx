import React, { useState, useEffect } from 'react';

const SetupWizard = ({ onComplete }) => {
  const [step, setStep] = useState(1);
  const [ollamaStatus, setOllamaStatus] = useState(null);
  const [hardware, setHardware] = useState(null);
  const [loading, setLoading] = useState(true);
  const [installingOllama, setInstallingOllama] = useState(false);
  const [pullingModels, setPullingModels] = useState(false);
  const [progressLog, setProgressLog] = useState('');
  const [selectedModels, setSelectedModels] = useState([]);

  const allAvailableModels = [
    { id: "qwen2.5:32b", name: "Qwen 32B (Document Parsing)" },
    { id: "qwen2.5-coder:32b", name: "Qwen Coder 32B (LaTeX Editing)" },
    { id: "deepseek-r1:32b", name: "DeepSeek-R1 32B (Log Analysis)" },
    { id: "qwen2.5:4b", name: "Qwen 4B (General/Fast)" },
    { id: "qwen2.5:7b-instruct", name: "Qwen 7B (General Instruct)" },
    { id: "deepseek-coder-v2:lite", name: "DeepSeek Coder Lite (Lightweight Coding)" },
    { id: "gemma:3b", name: "Gemma 3B (Fast Text)" }
  ];

  useEffect(() => {
    checkStatus();
  }, []);

  const checkStatus = async () => {
    setLoading(true);
    try {
      const ollamaRes = await fetch('/api/v1/system/ollama/status');
      const ollamaData = await ollamaRes.json();
      setOllamaStatus(ollamaData.installed);

      if (ollamaData.installed) {
        const hwRes = await fetch('/api/v1/system/hardware');
        const hwData = await hwRes.json();
        setHardware(hwData);
        setSelectedModels(hwData.recommended_models || []);
        setStep(2); // Move to hardware suite selection
      } else {
        setStep(1);
      }
    } catch (err) {
      console.error("Failed to check status", err);
    }
    setLoading(false);
  };

  const installOllama = async () => {
    setInstallingOllama(true);
    try {
      await fetch('/api/v1/system/ollama/install', { method: 'POST' });
      setProgressLog('Ollama installation started in the background. Please follow any system prompts...');
      
      // Poll for installation success
      const interval = setInterval(async () => {
        try {
          const res = await fetch('/api/v1/system/ollama/status');
          const data = await res.json();
          if (data.installed) {
            clearInterval(interval);
            setInstallingOllama(false);
            checkStatus(); // Re-check hardware and move to next step
          }
        } catch (e) {}
      }, 5000);
    } catch (err) {
      setProgressLog('Failed to start installation.');
      setInstallingOllama(false);
    }
  };

  const toggleModel = (modelId) => {
    setSelectedModels(prev => 
      prev.includes(modelId) ? prev.filter(m => m !== modelId) : [...prev, modelId]
    );
  };

  const pullModels = async () => {
    if (selectedModels.length === 0) {
      setProgressLog('Please select at least one model to install.');
      return;
    }
    
    setPullingModels(true);
    setProgressLog('Starting model downloads... This may take a while depending on your internet connection.');
    
    try {
      for (const model of selectedModels) {
        setProgressLog(`Pulling model: ${model}...`);
        await fetch('/api/v1/system/ollama/pull', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ model })
        });
        // Delay slightly between requests
        await new Promise(r => setTimeout(r, 2000));
      }
      setProgressLog('All selected models pulled successfully!');
      setTimeout(() => {
        if (onComplete) onComplete();
      }, 2000);
    } catch (err) {
      setProgressLog('Failed to pull models.');
    }
    setPullingModels(false);
  };

  if (loading) return <div className="p-10 text-center">Checking system requirements...</div>;

  return (
    <div className="flex flex-col items-center justify-center min-h-screen bg-gray-50 text-gray-800 p-4">
      <div className="w-full max-w-2xl bg-white rounded-xl shadow-lg p-8">
        <h1 className="text-3xl font-bold mb-2 text-center text-blue-600">AI Engine Setup</h1>
        
        {step === 1 && (
          <div className="flex flex-col items-center">
            <h2 className="text-xl font-semibold mb-4 text-gray-700">Ollama Not Found</h2>
            <p className="text-gray-600 text-center mb-6">
              Our platform relies on Ollama to run powerful AI models securely and locally on your machine.
            </p>
            <button 
              onClick={installOllama}
              disabled={installingOllama}
              className={`px-6 py-3 rounded-lg font-bold text-white transition-colors ${
                installingOllama ? 'bg-gray-400 cursor-not-allowed' : 'bg-blue-600 hover:bg-blue-700'
              }`}
            >
              {installingOllama ? 'Installing (Check System Prompts)...' : 'Install Ollama'}
            </button>
            {progressLog && <p className="mt-4 text-sm text-blue-500">{progressLog}</p>}
          </div>
        )}

        {step === 2 && hardware && (
          <div>
            <h2 className="text-xl font-semibold mb-4 text-green-600 flex items-center justify-center">
              <span className="mr-2">✓</span> Ollama Installed
            </h2>
            
            <div className="bg-gray-100 p-6 rounded-lg mb-6 border border-gray-200">
              <h3 className="font-bold text-gray-700 mb-2">Hardware Detected:</h3>
              <p className="text-blue-700 font-medium mb-4">{hardware.gpu_detected}</p>
              
              <h3 className="font-bold text-gray-700 mb-2">Recommended Configuration:</h3>
              <p className="text-lg text-indigo-700 font-bold mb-2">{hardware.recommended_suite}</p>
              
              <div className="mt-4">
                <h4 className="font-semibold text-gray-600 mb-2">Select Models to Install:</h4>
                <div className="space-y-2">
                  {allAvailableModels.map(model => (
                    <label key={model.id} className="flex items-center space-x-3 cursor-pointer">
                      <input 
                        type="checkbox" 
                        className="form-checkbox h-5 w-5 text-indigo-600 rounded focus:ring-indigo-500"
                        checked={selectedModels.includes(model.id)}
                        onChange={() => toggleModel(model.id)}
                        disabled={pullingModels}
                      />
                      <span className="text-gray-700">{model.name} <span className="text-gray-400 text-sm">({model.id})</span></span>
                    </label>
                  ))}
                </div>
              </div>
            </div>

            <div className="flex flex-col items-center">
              <button 
                onClick={pullModels}
                disabled={pullingModels || selectedModels.length === 0}
                className={`w-full px-6 py-4 rounded-lg font-bold text-white transition-colors text-lg ${
                  (pullingModels || selectedModels.length === 0) ? 'bg-indigo-400 cursor-not-allowed' : 'bg-indigo-600 hover:bg-indigo-700 shadow-md'
                }`}
              >
                {pullingModels ? 'Downloading AI Models...' : `Install Selected Models`}
              </button>
              {progressLog && <p className="mt-4 text-sm font-mono text-gray-500 text-center">{progressLog}</p>}
            </div>
            
            {!pullingModels && (
              <div className="mt-4 text-center">
                <button onClick={() => { if(onComplete) onComplete() }} className="text-gray-400 hover:text-gray-600 text-sm">
                  Skip for now (I already have models)
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export default SetupWizard;
