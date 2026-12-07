/**
 * AI 闪光点官网站点配置。
 *
 * ICP_NUMBER：工信部备案号（拿到后只改这里，三个页面页脚自动同步）。
 * 未拿到时保持空字符串 —— 页脚会隐藏备案号区块，避免显示占位符。
 */
window.FP_SITE = {
  ICP_NUMBER: '',
  ICP_LINK: 'https://beian.miit.gov.cn/',

  VERSION: '0.7.2',
  DOWNLOAD_BASE: '/flashpoint/download/',

  // 安装包信息（0.7.2，2026-11-24 构建）
  PACKAGE: {
    file: 'flashpoint_0.7.2_x64-setup.exe',
    size: '10.9 MiB',
    sha256: 'e4f11d1697f53998f20956841045449d2deb5a24865f4edbaa48ff202f2fad23',
    sha256File: 'flashpoint_0.7.2_x64-setup.exe.sha256'
  },

  // 历史版本归档
  ARCHIVE: [
    { version: '0.7.1', file: 'flashpoint_0.7.1_x64-setup.exe',
      sha256: 'd6ffa956103607e157e6568619044ed1b7532b785961155848e70db74c8efc6e' },
    { version: '0.7.0', file: 'flashpoint_0.7.0_x64-setup.exe',
      sha256: 'be8780247ccae1b6df6da699e10ae82b23d890ea9c9fc9d305c828ec1d430f00' },
    { version: '0.6.1', file: 'flashpoint_0.6.1_x64-setup.exe',
      sha256: '09bce5061a2e3e8feeb84fcc74914c3a270254c7277453eb3192ab2dfa1a8869' }
  ],

  // 免费额度与解锁规则（金额待定，不写在这里）
  FREE_QUOTA: 3,
  FREE_QUOTA_UNIT: '次碰撞',

  LINKS: {
    repo: 'https://github.com/KratosLee-6/flashpoint',
    publicRepo: 'https://github.com/KratosLee-6/flashpoint'
  }
};
