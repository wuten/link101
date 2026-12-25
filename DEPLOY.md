# 发布与更新

## 第一次发布

1. 在 GitHub 新建**公开**仓库 `link101`，不要勾选自动添加 README。
2. 打开仓库的 Settings → Pages，把 Source 选为 **GitHub Actions**。
3. 在本目录执行：

   ```bash
   git init -b main
   git add .
   git commit -m "链路 101：第 1～7 章与附录"
   git remote add origin https://github.com/wuten/link101.git
   git push -u origin main
   ```

4. 在 Actions 页等“发布书站”变绿，然后打开 <https://wuten.github.io/link101/>。

## 本地预览

需要 Node.js 18 以上：`npm install`，然后 `npm run dev`。

## 发布新的一章（以第 8 章为例）

1. 复制 `part4/README.md`、`part4/ch08.md`、`assets/ch08/`、`code/ch08/` 到本仓库相同位置。
2. 运行 `python3 code/appendix/make_appendix.py`，附录 C 会加入新章的法则。
3. 修改 `README.md` 开头的“目前已发布……”一句。
4. 提交并推送。侧栏和首页目录会自动把“待发布”换成链接，不用改配置。

推送前先看 `git status`，确认没有带上还不想公开的章节。公开仓库的历史是可以翻查的，删掉文件并不能撤回。

## 换署名或域名

- 署名、仓库名、站点地址：改 `.vitepress/book.config.mjs`。署名另见 `LICENSE.md` 和 `code/LICENSE`。
- 绑定自己的域名：在 Settings → Pages 填写域名并按提示配置 DNS，再把 `host` 改为新域名、`base` 改为 `'/'`。
