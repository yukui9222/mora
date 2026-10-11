---
name: blog-search
description: "检索博客文章并展示真实结果；包括收集检索主题，不用于旅行业务查询或预订变更"
assistant: blog_search
keywords: ["blog","article","博客","文章"]
default: true
---

# Search blog posts
Clarify the user's keywords if missing, then use search_blog_posts.
Show the returned title, excerpt and link in a readable format.
If no results match, offer revised keywords. Do not fabricate articles or links.
