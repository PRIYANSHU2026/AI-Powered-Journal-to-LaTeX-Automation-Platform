import React, { useState } from 'react';
import CheckCircleIcon from '@mui/icons-material/CheckCircle';
import PendingIcon from '@mui/icons-material/Pending';
import SendIcon from '@mui/icons-material/Send';
import AutoFixHighIcon from '@mui/icons-material/AutoFixHigh';

export default function AiControlCenter() {
  const [activeTab, setActiveTab] = useState('review'); // 'review', 'chat', 'dashboard'

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', background: 'var(--surface-bg)', borderLeft: '1px solid var(--surface-border)' }}>
      {/* Tabs */}
      <div style={{ display: 'flex', borderBottom: '1px solid var(--surface-border)', background: 'var(--surface-card)' }}>
        <button 
          style={{ flex: 1, padding: '0.75rem', background: 'transparent', border: 'none', borderBottom: activeTab === 'review' ? '2px solid var(--color-primary-500)' : '2px solid transparent', color: activeTab === 'review' ? 'var(--color-primary-500)' : 'var(--text-secondary)', cursor: 'pointer', fontWeight: 600, fontSize: '0.8rem' }}
          onClick={() => setActiveTab('review')}
        >
          AI Review
        </button>
        <button 
          style={{ flex: 1, padding: '0.75rem', background: 'transparent', border: 'none', borderBottom: activeTab === 'chat' ? '2px solid var(--color-primary-500)' : '2px solid transparent', color: activeTab === 'chat' ? 'var(--color-primary-500)' : 'var(--text-secondary)', cursor: 'pointer', fontWeight: 600, fontSize: '0.8rem' }}
          onClick={() => setActiveTab('chat')}
        >
          Chat
        </button>
        <button 
          style={{ flex: 1, padding: '0.75rem', background: 'transparent', border: 'none', borderBottom: activeTab === 'dashboard' ? '2px solid var(--color-primary-500)' : '2px solid transparent', color: activeTab === 'dashboard' ? 'var(--color-primary-500)' : 'var(--text-secondary)', cursor: 'pointer', fontWeight: 600, fontSize: '0.8rem' }}
          onClick={() => setActiveTab('dashboard')}
        >
          Status
        </button>
      </div>

      {/* Content */}
      <div style={{ flex: 1, overflowY: 'auto', padding: '1rem' }}>
        {activeTab === 'review' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            <div style={{ background: 'var(--surface-card)', padding: '1rem', borderRadius: '8px', border: '1px solid var(--surface-border)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
                <span style={{ fontWeight: 600, fontSize: '0.9rem' }}>Grammar Score</span>
                <span style={{ color: 'var(--color-success)', fontWeight: 'bold' }}>92/100</span>
              </div>
              <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', margin: '0 0 0.5rem 0' }}>2 minor passive voice issues detected.</p>
              <button className="btn btn-secondary" style={{ width: '100%', fontSize: '0.75rem' }}><AutoFixHighIcon fontSize="small" style={{ marginRight: '0.25rem' }}/> Fix All</button>
            </div>

            <div style={{ background: 'var(--surface-card)', padding: '1rem', borderRadius: '8px', border: '1px solid var(--surface-border)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
                <span style={{ fontWeight: 600, fontSize: '0.9rem' }}>Formatting Score</span>
                <span style={{ color: 'var(--color-warning)', fontWeight: 'bold' }}>85/100</span>
              </div>
              <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', margin: '0 0 0.5rem 0' }}>Citation [4] is missing DOI.</p>
              <button className="btn btn-secondary" style={{ width: '100%', fontSize: '0.75rem' }}><AutoFixHighIcon fontSize="small" style={{ marginRight: '0.25rem' }}/> Auto-Format</button>
            </div>
            
            <div style={{ background: 'var(--surface-card)', padding: '1rem', borderRadius: '8px', border: '1px solid var(--surface-border)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
                <span style={{ fontWeight: 600, fontSize: '0.9rem' }}>Figure Validation</span>
                <span style={{ color: 'var(--color-success)', fontWeight: 'bold' }}>Passed</span>
              </div>
              <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', margin: '0 0 0.5rem 0' }}>All figures are referenced in text.</p>
            </div>
          </div>
        )}

        {activeTab === 'chat' && (
          <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
            <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '1rem', marginBottom: '1rem' }}>
              <div style={{ background: 'var(--surface-card)', padding: '0.75rem', borderRadius: '8px', alignSelf: 'flex-start', maxWidth: '85%' }}>
                <p style={{ margin: 0, fontSize: '0.85rem' }}>How can I help you format this manuscript?</p>
              </div>
              <div style={{ background: 'var(--color-primary-500)', color: 'white', padding: '0.75rem', borderRadius: '8px', alignSelf: 'flex-end', maxWidth: '85%' }}>
                <p style={{ margin: 0, fontSize: '0.85rem' }}>Change all tables to Springer format.</p>
              </div>
              <div style={{ background: 'var(--surface-card)', padding: '0.75rem', borderRadius: '8px', alignSelf: 'flex-start', maxWidth: '85%' }}>
                <p style={{ margin: 0, fontSize: '0.85rem' }}>I have updated Table 1 and Table 2 to adhere to Springer guidelines. Review the changes on Page 3.</p>
                <div style={{ display: 'flex', gap: '0.5rem', marginTop: '0.5rem' }}>
                  <button className="btn btn-primary" style={{ fontSize: '0.7rem', padding: '0.2rem 0.5rem' }}>Accept</button>
                  <button className="btn btn-secondary" style={{ fontSize: '0.7rem', padding: '0.2rem 0.5rem' }}>Reject</button>
                </div>
              </div>
            </div>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <input type="text" placeholder="e.g. 'Reduce to 8 pages'" style={{ flex: 1, padding: '0.5rem', borderRadius: '4px', border: '1px solid var(--surface-border)', background: 'var(--surface-card)', color: 'var(--text-primary)' }} />
              <button className="btn btn-primary" style={{ padding: '0.5rem' }}><SendIcon fontSize="small" /></button>
            </div>
          </div>
        )}

        {activeTab === 'dashboard' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
            <h3 style={{ margin: '0 0 0.5rem 0', fontSize: '1rem', color: 'var(--text-primary)' }}>Publication Readiness</h3>
            
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
              <CheckCircleIcon style={{ color: 'var(--color-success)' }} fontSize="small" />
              <span style={{ fontSize: '0.85rem', color: 'var(--text-primary)' }}>PDF Generated</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
              <CheckCircleIcon style={{ color: 'var(--color-success)' }} fontSize="small" />
              <span style={{ fontSize: '0.85rem', color: 'var(--text-primary)' }}>Template Applied (Springer)</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
              <CheckCircleIcon style={{ color: 'var(--color-success)' }} fontSize="small" />
              <span style={{ fontSize: '0.85rem', color: 'var(--text-primary)' }}>Figures Verified</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
              <CheckCircleIcon style={{ color: 'var(--color-success)' }} fontSize="small" />
              <span style={{ fontSize: '0.85rem', color: 'var(--text-primary)' }}>Equations Verified</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
              <PendingIcon style={{ color: 'var(--color-warning)' }} fontSize="small" />
              <span style={{ fontSize: '0.85rem', color: 'var(--text-primary)' }}>Grammar Review Pending</span>
            </div>
            
            <div style={{ marginTop: '1rem', padding: '1rem', background: 'rgba(234, 179, 8, 0.1)', borderRadius: '8px', border: '1px solid var(--color-warning)' }}>
              <h4 style={{ margin: '0 0 0.5rem 0', color: 'var(--color-warning)', fontSize: '0.85rem' }}>Submission Status</h4>
              <p style={{ margin: 0, fontSize: '0.8rem', color: 'var(--text-secondary)' }}>Address pending grammar issues before exporting for submission.</p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
