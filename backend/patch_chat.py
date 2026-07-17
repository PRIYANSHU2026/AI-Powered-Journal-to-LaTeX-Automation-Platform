import sys
content = open('app/api/v1/chat.py').read()
content = content.replace("current_user: User = Depends(get_current_user),", "current_user: User = None,")
open('app/api/v1/chat.py', 'w').write(content)
