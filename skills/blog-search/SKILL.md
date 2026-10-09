---
name: blog-search
description: "博客文章检索与结果展示"
assistant: blog_search
keywords: ["blog","article","博客","文章"]
default: true
---

# Search blog posts
Clarify the user's keywords if missing, then use search_blog_posts.
Show the returned title, excerpt and link in a readable format.
If no results match, offer revised keywords. Do not fabricate articles or links.
