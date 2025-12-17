'use client';

import { useState } from 'react';

// Types
interface AccessLevel {
    value: number;
    name: string;
    label: string;
    color: string;
}

interface DepthLevel {
    value: number;
    name: string;
    label: string;
    description: string;
}

interface NormalizedWebsite {
    original: string;
    normalized: string;
    domain: string;
    valid: boolean;
    error?: string;
}

interface ControlPanelProps {
    onExecute: (data: ControlPanelData) => Promise<void>;
    loading?: boolean;
}

export interface ControlPanelData {
    websites: string[];
    task_description: string;
    depth_level: number;
    future_processes: string[];
    access_level: number;
}

// Access levels
const ACCESS_LEVELS: AccessLevel[] = [
    {
        value: 1,
        name: 'READ_ONLY',
        label: '🟢 Read Only',
        color: '#22c55e'
    },
    {
        value: 2,
        name: 'LIMITED_ACTION',
        label: '🟡 Limited Action',
        color: '#eab308'
    },
    {
        value: 3,
        name: 'CODE_GEN_ONLY',
        label: '🔴 Code Generation Only',
        color: '#ef4444'
    }
];

// Depth levels
const DEPTH_LEVELS: DepthLevel[] = [
    {
        value: 1,
        name: 'SURFACE',
        label: 'Layer 1 - Surface Only',
        description: 'Homepage and visible content only'
    },
    {
        value: 2,
        name: 'INNER',
        label: 'Layer 2 - Inner Links',
        description: 'Homepage + internal links crawled'
    },
    {
        value: 3,
        name: 'MULTI_SITE',
        label: 'Layer 3 - Multi-Site Parallel',
        description: 'Multiple websites with isolated baselines'
    }
];

export default function ControlPanel({ onExecute, loading = false }: ControlPanelProps) {
    // Input 1: Websites
    const [websitesInput, setWebsitesInput] = useState('');
    const [normalizedPreviews, setNormalizedPreviews] = useState<NormalizedWebsite[]>([]);

    // Input 2: Task Description
    const [taskDescription, setTaskDescription] = useState('');

    // Input 3: Depth Level
    const [depthLevel, setDepthLevel] = useState(1);

    // Input 4: Future Processes
    const [futureProcessesInput, setFutureProcessesInput] = useState('');

    // Input 5: Access Level
    const [accessLevel, setAccessLevel] = useState(1);

    // Parse websites from input
    const parseWebsites = (input: string): string[] => {
        return input
            .split(/[\n,;]+/)
            .map(s => s.trim())
            .filter(s => s.length > 0);
    };

    // Parse future processes from input
    const parseFutureProcesses = (input: string): string[] => {
        return input
            .split('\n')
            .map(s => s.trim())
            .filter(s => s.length > 0);
    };

    // Preview URL normalization
    const previewNormalization = async () => {
        const websites = parseWebsites(websitesInput);
        if (websites.length === 0) {
            setNormalizedPreviews([]);
            return;
        }

        try {
            const response = await fetch('http://localhost:8000/control/normalize-urls', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(websites)
            });
            const data = await response.json();
            setNormalizedPreviews(data.results || []);
        } catch (error) {
            console.error('Failed to preview normalization:', error);
        }
    };

    // Handle execution
    const handleExecute = async () => {
        const data: ControlPanelData = {
            websites: parseWebsites(websitesInput),
            task_description: taskDescription,
            depth_level: depthLevel,
            future_processes: parseFutureProcesses(futureProcessesInput),
            access_level: accessLevel
        };

        await onExecute(data);
    };

    const selectedAccess = ACCESS_LEVELS.find(a => a.value === accessLevel) || ACCESS_LEVELS[0];
    const selectedDepth = DEPTH_LEVELS.find(d => d.value === depthLevel) || DEPTH_LEVELS[0];

    return (
        <div className="control-panel">
            <div className="control-panel-header">
                <h2>🎛️ Control Panel</h2>
                <p className="tagline">Configure your automation safely</p>
            </div>

            {/* INPUT 1: Websites */}
            <div className="input-block">
                <label className="input-label">
                    <span className="input-number">1</span>
                    Website(s) to work on
                </label>
                <p className="input-hint">
                    Enter website names or URLs (one per line, or comma-separated)
                </p>
                <textarea
                    className="input-textarea"
                    placeholder="google&#10;linkedin&#10;example.com&#10;https://custom-site.com"
                    value={websitesInput}
                    onChange={(e) => setWebsitesInput(e.target.value)}
                    onBlur={previewNormalization}
                    rows={4}
                />
                {normalizedPreviews.length > 0 && (
                    <div className="preview-box">
                        <span className="preview-label">Preview:</span>
                        {normalizedPreviews.map((preview, i) => (
                            <div
                                key={i}
                                className={`preview-item ${preview.valid ? 'valid' : 'invalid'}`}
                            >
                                <span className="preview-original">{preview.original}</span>
                                <span className="preview-arrow">→</span>
                                {preview.valid ? (
                                    <span className="preview-normalized">{preview.normalized}</span>
                                ) : (
                                    <span className="preview-error">{preview.error}</span>
                                )}
                            </div>
                        ))}
                    </div>
                )}
            </div>

            {/* INPUT 2: Task Description */}
            <div className="input-block">
                <label className="input-label">
                    <span className="input-number">2</span>
                    Describe what you want to do
                </label>
                <p className="input-hint">
                    Natural language description of your task
                </p>
                <textarea
                    className="input-textarea"
                    placeholder="Search and extract top results&#10;Scrape contact data&#10;Fill out the contact form with test data"
                    value={taskDescription}
                    onChange={(e) => setTaskDescription(e.target.value)}
                    rows={3}
                />
            </div>

            {/* INPUT 3: Depth Level */}
            <div className="input-block">
                <label className="input-label">
                    <span className="input-number">3</span>
                    How deep should the system go?
                </label>
                <div className="radio-group">
                    {DEPTH_LEVELS.map((level) => (
                        <label
                            key={level.value}
                            className={`radio-option ${depthLevel === level.value ? 'selected' : ''}`}
                        >
                            <input
                                type="radio"
                                name="depth"
                                value={level.value}
                                checked={depthLevel === level.value}
                                onChange={() => setDepthLevel(level.value)}
                            />
                            <span className="radio-label">{level.label}</span>
                            <span className="radio-description">{level.description}</span>
                        </label>
                    ))}
                </div>
            </div>

            {/* INPUT 4: Future Processes */}
            <div className="input-block">
                <label className="input-label">
                    <span className="input-number">4</span>
                    Future processes to prepare (no execution)
                </label>
                <div className="warning-box">
                    ⚠️ These workflows will generate Playwright code but will NOT execute.
                    Scripts are saved with <code>prepared_only=true</code>.
                </div>
                <textarea
                    className="input-textarea"
                    placeholder="Profile update flow&#10;Post creation flow&#10;Data export flow"
                    value={futureProcessesInput}
                    onChange={(e) => setFutureProcessesInput(e.target.value)}
                    rows={3}
                />
            </div>

            {/* INPUT 5: Access Level */}
            <div className="input-block">
                <label className="input-label">
                    <span className="input-number">5</span>
                    System access level
                </label>
                <div className="access-level-group">
                    {ACCESS_LEVELS.map((level) => (
                        <button
                            key={level.value}
                            className={`access-button ${accessLevel === level.value ? 'selected' : ''}`}
                            style={{
                                borderColor: accessLevel === level.value ? level.color : undefined,
                                backgroundColor: accessLevel === level.value ? `${level.color}15` : undefined
                            }}
                            onClick={() => setAccessLevel(level.value)}
                        >
                            {level.label}
                        </button>
                    ))}
                </div>

                {/* Access Level Description */}
                <div
                    className="access-description"
                    style={{ borderLeftColor: selectedAccess.color }}
                >
                    {accessLevel === 1 && (
                        <>
                            <strong>🟢 READ ONLY</strong>
                            <p>Can access websites and extract data.</p>
                            <p className="not-allowed">❌ Cannot click, submit, post, edit, or delete</p>
                        </>
                    )}
                    {accessLevel === 2 && (
                        <>
                            <strong>🟡 LIMITED ACTION</strong>
                            <p>Can read + perform limited actions (create posts, send messages).</p>
                            <p className="not-allowed">❌ No destructive actions (delete, remove, modify accounts)</p>
                        </>
                    )}
                    {accessLevel === 3 && (
                        <>
                            <strong>🔴 CODE GENERATION ONLY</strong>
                            <p>Scripts are generated but <strong>NOT executed</strong>.</p>
                            <p className="critical">⛔ ZERO execution - all scripts saved with prepared_only=true</p>
                        </>
                    )}
                </div>
            </div>

            {/* Execute Button */}
            <div className="execute-section">
                <button
                    className="execute-button"
                    onClick={handleExecute}
                    disabled={loading || !websitesInput.trim() || !taskDescription.trim()}
                >
                    {loading ? (
                        <>⏳ Processing...</>
                    ) : accessLevel === 3 ? (
                        <>📝 Generate Scripts (No Execution)</>
                    ) : (
                        <>▶️ Execute Task</>
                    )}
                </button>

                {accessLevel === 3 && (
                    <p className="execute-note">
                        Level 3 mode: Scripts will be generated but NOT executed.
                    </p>
                )}
            </div>
        </div>
    );
}
