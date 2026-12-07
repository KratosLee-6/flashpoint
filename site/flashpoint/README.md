# AI 闪光点 · Skill 碰撞台 — 官网静态包

本目录是 `kratoslee.cn/flashpoint/` 的源文件。部署到服务器：

```
/var/www/kratoslee/site/flashpoint/
```

## 页面

| 文件 | URL | 用途 |
|---|---|---|
| `index.html` | `/flashpoint/` | 产品首页 |
| `pricing.html` | `/flashpoint/pricing/` | 付费说明页 |
| `download.html` | `/flashpoint/download/` | 安装包下载页 |
| `assets/` | — | logo、截图、演示 GIF |

## 页脚备案号

三个页面页脚统一引用 `assets/site-config.js` 的 `ICP_NUMBER`。
拿到工信部备案号后**只改这一处**，重新部署即可。

## 内容边界（改文案时务必守住）

- 如实描述：用户自带模型接口与密钥；应用内置服务商预设含境外厂商。
- 不承诺 AI 生成结果的正确性；碰撞结论需人工核验。
- 未取得支付宝签约前，`pricing.html` **只写免费额度与解锁规则，不写金额**。
- 安装包未做代码签名，需在下载页提示 SmartScreen 提示。

## 部署

```bash
rsync -a --delete site/flashpoint/ root@<server>:/var/www/kratoslee/site/flashpoint/
chown -R www-data:www-data /var/www/kratoslee/site/flashpoint
```

nginx 侧由 `/flashpoint/` location 提供（已在服务器 `kratoslee.cn` 站点配置中）。
