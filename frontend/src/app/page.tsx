'use client';

import { useState, useEffect, useRef } from 'react';
import axios from 'axios';
import styles from './page.module.css';
import ControlPanel, { ControlPanelData } from '../components/ControlPanel';

const API_BASE = 'http://localhost:8000';

interface WebsiteResult {
    website: string;
    domain: string;
    status: string;
    execution_id?: string;
    baseline_id?: string;
    task_script_id?: string;
    prepared_only?: boolean;
    message?: string;
    error?: string;
    blocked_actions?: string[];
}

interface ExecutionResponse {
    request_id: string;
    websites_processed: number;
    website_results: WebsiteResult[];
    prepared_scripts: number;
    access_level: number;
    access_level_description: string;
    warnings: string[];
}

export default function Home() {
    const [loading, setLoading] = useState(false);
    const [lastResponse, setLastResponse] = useState<ExecutionResponse | null>(null);
    const [logs, setLogs] = useState<string[]>([]);
    const [liveScreenshot, setLiveScreenshot] = useState<string | null>(null);
    const wsRef = useRef<WebSocket | null>(null);

    const addLog = (message: string) => {
        const timestamp = new Date().toLocaleTimeString();
        setLogs(prev => [...prev, `[${timestamp}] ${message}`]);
    };

    const handleExecute = async (data: ControlPanelData) => {
        setLoading(true);
        setLogs([]);
        setLastResponse(null);

        addLog(`Starting execution with ${data.websites.length} website(s)`);
        addLog(`Access Level: ${data.access_level === 3 ? '🔴 CODE GEN ONLY' : data.access_level === 2 ? '🟡 LIMITED' : '🟢 READ ONLY'}`);
        addLog(`Depth Level: Layer ${data.depth_level}`);

        try {
            const response = await axios.post<ExecutionResponse>(`${API_BASE}/control/execute`, data);
            const result = response.data;

            setLastResponse(result);
            addLog(`✅ Processed ${result.websites_processed} website(s)`);

            if (result.prepared_scripts > 0) {
                addLog(`📝 Generated ${result.prepared_scripts} prepared script(s)`);
            }

            // Log individual results
            for (const wr of result.website_results) {
                if (wr.status === 'queued') {
                    addLog(`⏳ ${wr.domain}: Task queued (ID: ${wr.execution_id})`);
                } else if (wr.status === 'script_generated') {
                    addLog(`📝 ${wr.domain}: Script generated (prepared_only=true)`);
                } else if (wr.status === 'permission_denied') {
                    addLog(`🚫 ${wr.domain}: Permission denied - ${wr.error}`);
                } else if (wr.status === 'error') {
                    addLog(`❌ ${wr.domain}: Error - ${wr.error}`);
                }
            }

            // Log warnings
            for (const warning of result.warnings) {
                addLog(`⚠️ ${warning}`);
            }

        } catch (error: any) {
            addLog(`❌ Error: ${error.response?.data?.detail || error.message}`);
        } finally {
            setLoading(false);
        }
    };

    const getStatusBadge = (status: string) => {
        const statusMap: Record<string, { class: string; label: string }> = {
            queued: { class: 'badge-info', label: '⏳ Queued' },
            script_generated: { class: 'badge-success', label: '📝 Generated' },
            permission_denied: { class: 'badge-warning', label: '🚫 Denied' },
            error: { class: 'badge-error', label: '❌ Error' }
        };
        return statusMap[status] || { class: 'badge-info', label: status };
    };

    return (
        <main className={styles.main}>
            {/* Header */}
            <header className={styles.header}>
                <div className={styles.logo}>
                    <span className={styles.logoIcon}>🤖</span>
                    <h1>AI Web Automation</h1>
                </div>
                <p className={styles.tagline}>Powered by Gemini AI & Playwright | 3-Day Hardened Platform</p>
            </header>

            <div className={styles.content}>
                {/* Left Panel - Control Panel */}
                <div className={styles.controlSection}>
                    <ControlPanel onExecute={handleExecute} loading={loading} />
                </div>

                {/* Right Panel - Results & Logs */}
                <div className={styles.resultsSection}>
                    {/* Results */}
                    {lastResponse && (
                        <div className="card animate-fadeIn">
                            <h3>📊 Results</h3>
                            <div className={styles.resultsSummary}>
                                <span>Request ID: <code>{lastResponse.request_id.slice(0, 8)}...</code></span>
                                <span>Websites: {lastResponse.websites_processed}</span>
                                <span>Prepared Scripts: {lastResponse.prepared_scripts}</span>
                            </div>

                            <div className={styles.websiteResults}>
                                {lastResponse.website_results.map((result, i) => {
                                    const badge = getStatusBadge(result.status);
                                    return (
                                        <div key={i} className={styles.websiteResultItem}>
                                            <div className={styles.websiteResultHeader}>
                                                <span className={styles.websiteDomain}>{result.domain}</span>
                                                <span className={`badge ${badge.class}`}>{badge.label}</span>
                                            </div>
                                            {result.message && (
                                                <p className={styles.websiteMessage}>{result.message}</p>
                                            )}
                                            {result.error && (
                                                <p className={styles.websiteError}>❌ {result.error}</p>
                                            )}
                                            {result.prepared_only && (
                                                <p className={styles.preparedNote}>
                                                    📝 Script saved with <code>prepared_only=true</code> (not executed)
                                                </p>
                                            )}
                                            {result.blocked_actions && result.blocked_actions.length > 0 && (
                                                <p className={styles.blockedActions}>
                                                    🚫 Blocked: {result.blocked_actions.join(', ')}
                                                </p>
                                            )}
                                        </div>
                                    );
                                })}
                            </div>

                            {lastResponse.warnings.length > 0 && (
                                <div className={styles.warningsSection}>
                                    <h4>⚠️ Warnings</h4>
                                    {lastResponse.warnings.map((w, i) => (
                                        <p key={i} className={styles.warningItem}>{w}</p>
                                    ))}
                                </div>
                            )}
                        </div>
                    )}

                    {/* Logs */}
                    <div className={`card ${styles.logsCard}`}>
                        <h3>📋 Execution Log</h3>
                        <div className={styles.logsContainer}>
                            {logs.map((log, i) => (
                                <div key={i} className={styles.logLine}>{log}</div>
                            ))}
                            {logs.length === 0 && (
                                <p className={styles.emptyState}>Configure and execute to see logs</p>
                            )}
                        </div>
                    </div>

                    {/* Safety Info */}
                    <div className="card">
                        <h3>🔒 Safety Status</h3>
                        <div className={styles.safetyGrid}>
                            <div className={styles.safetyItem}>
                                <span className={styles.safetyIcon}>✅</span>
                                <span>JSON-Only AI</span>
                            </div>
                            <div className={styles.safetyItem}>
                                <span className={styles.safetyIcon}>✅</span>
                                <span>Confidence Gating</span>
                            </div>
                            <div className={styles.safetyItem}>
                                <span className={styles.safetyIcon}>✅</span>
                                <span>Baseline Immutable</span>
                            </div>
                            <div className={styles.safetyItem}>
                                <span className={styles.safetyIcon}>✅</span>
                                <span>Selector-Only Healing</span>
                            </div>
                            <div className={styles.safetyItem}>
                                <span className={styles.safetyIcon}>✅</span>
                                <span>Permission Gating</span>
                            </div>
                            <div className={styles.safetyItem}>
                                <span className={styles.safetyIcon}>✅</span>
                                <span>Full Audit Trail</span>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </main>
    );
}
