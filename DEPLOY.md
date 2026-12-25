# 发布与更新

## 第一次发布

1. 在 GitHub 新建**公开**仓库 `link101`，不要勾选自动添加 README。
2. 打开仓库的 Settings → Pages，把 Source 选为 **GitHub Actions**。
3. 在本目录执行：

   ```bash
   git init -b main
   git add .
   git commit -m "链路 101：全书 18 章与附录"
   git remote add origin https://github.com/wuten/link101.git
   git push -u origin main
   ```

4. 在 Actions 页等“发布书站”变绿，然后打开 <https://wuten.github.io/link101/>。

## 本地预览

需要 Node.js 18 以上：`npm install`，然后 `npm run dev`。

## 修改书稿

1. 改完正文后运行 `python3 code/appendix/make_appendix.py`，同步附录 A、C。
2. 运行 `python3 tools/check_refs.py`，应显示“问题 0 处”。
3. `git add .`、`git commit`、`git push`，几分钟后网站自动更新。

## 换署名或域名

- 署名、仓库名、站点地址：改 `.vitepress/book.config.mjs`。署名另见 `LICENSE.md` 和 `code/LICENSE`。
- 绑定自己的域名：在 Settings → Pages 填写域名并按提示配置 DNS，再把 `host` 改为新域名、`base` 改为 `'/'`。
