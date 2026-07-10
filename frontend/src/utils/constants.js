export const JOURNAL_TEMPLATES = [
  {
    id: 'ieee',
    name: 'IEEE Conference',
    publisher: 'IEEE',
    description: 'IEEE Conference proceedings with two-column layout',
    icon: '📡',
    color: '#0277BD',
  },
  {
    id: 'springer',
    name: 'Springer Nature',
    publisher: 'Springer Nature',
    description: 'Springer Nature (sn-jnl) template for journals',
    icon: '📘',
    color: '#1565C0',
  },
  {
    id: 'acm',
    name: 'ACM SIGCONF',
    publisher: 'ACM',
    description: 'ACM SIGCONF conference proceedings template',
    icon: '💻',
    color: '#2962FF',
  },
  {
    id: 'elsevier',
    name: 'Elsevier Journal',
    publisher: 'Elsevier',
    description: 'Elsevier preprint format with line numbering',
    icon: '📙',
    color: '#EF6C00',
  },
  {
    id: 'nature',
    name: 'Nature',
    publisher: 'Nature Publishing Group',
    description: 'Nature-style manuscript with specific formatting',
    icon: '🌿',
    color: '#2E7D32',
  },
];

export const FILE_TYPE_ICONS = {
  pdf: '📄',
  docx: '📝',
  markdown: '📋',
  txt: '📃',
  tex: '📐',
  png: '🖼️',
  jpg: '🖼️',
  jpeg: '🖼️',
  svg: '🎨',
};

export const PROJECT_STATUS = {
  created: { label: 'Created', variant: 'info' },
  processing: { label: 'Processing', variant: 'warning' },
  analyzed: { label: 'Analyzed', variant: 'info' },
  generated: { label: 'Generated', variant: 'success' },
  compiled: { label: 'Compiled', variant: 'success' },
  failed: { label: 'Failed', variant: 'error' },
};
