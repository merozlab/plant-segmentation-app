/**
 * Copyright (c) Meta Platforms, Inc. and affiliates.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
import { useCallback, useEffect, useState } from 'react';
import { INFERENCE_API_ENDPOINT } from '@/demo/DemoConfig';

type PresetInfo = {
  name: string;
  description: string;
  technical_detail: string;
  model_size: string;
  resolution: number;
  memory_per_frame_mb?: number;
  estimated_max_frames?: number;
};

type PresetsResponse = Record<string, PresetInfo>;

export default function ModelPresetSelector() {
  const [preset, setPreset] = useState<PresetInfo | null>(null);
  const [loading, setLoading] = useState(false);

  const fetchPresets = useCallback(async () => {
    try {
      setLoading(true);
      const response = await fetch(`${INFERENCE_API_ENDPOINT}/presets`);
      const data: PresetsResponse = await response.json();
      // SAM3 has a single preset — use the first (and only) entry
      const firstPreset = Object.values(data)[0];
      if (firstPreset) {
        setPreset(firstPreset);
      }
    } catch (error) {
      console.error('Failed to fetch presets:', error);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchPresets();
  }, [fetchPresets]);

  return (
    <div className="rounded-lg border border-white/10 bg-white/5 mb-4">
      <div className="p-3">
        <div className="flex items-center gap-2 mb-1">
          <span className="text-sm font-semibold text-white/90">Model</span>
        </div>
        {loading ? (
          <div className="text-white/60 text-xs">Loading...</div>
        ) : preset ? (
          <div>
            <div className="text-sm font-semibold text-white mb-1">{preset.name}</div>
            <div className="text-xs text-white/70 mb-1">{preset.description}</div>
            <div className="text-xs text-white/50 flex items-center justify-between">
              <span>{preset.technical_detail}</span>
              {preset.estimated_max_frames && (
                <span className="text-white/60">~{preset.estimated_max_frames} frames</span>
              )}
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}
