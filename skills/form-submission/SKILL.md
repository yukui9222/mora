---
name: form-submission
description: "收集并确认联系表单"
assistant: form_submission
keywords: ["form","submit","表单","提交","联系"]
default: true
---

# Submit a contact form
Collect 'your-name' (full name), 'your-email' and 'your-subject' from the user.
Ask for any missing required fields. Include '_wpcf7': 942 in the form data.
Confirm the collected information with the user before calling submit_form.
Report success only from the actual tool result; an unsubmitted form is not complete.
