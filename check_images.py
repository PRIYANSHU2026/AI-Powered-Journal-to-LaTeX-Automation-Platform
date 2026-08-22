import fitz

pdf_path = "/Users/priyanshutiwari/Desktop/AI-Powered-Journal-to-LaTeX-Automation-Platform/backend/storage/uploads/30af900f-1b78-429e-9638-3a2482f34211/documents/375d259447ea4975b05dd190a07f4fd1_ Predicting Enzyme Property Alterations- A Machine Learning        Approach to Analyzing Single Mutations .pdf"
doc = fitz.open(pdf_path)
for i in range(len(doc)):
    page = doc[i]
    images = page.get_images(full=True)
    print(f"Page {i+1}: {len(images)} images")
    
