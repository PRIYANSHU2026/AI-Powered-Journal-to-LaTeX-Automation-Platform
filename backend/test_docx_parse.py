import asyncio
from app.services.docx_parser import docx_parser

def test():
    path = "./storage/uploads/f41f3706-5846-4ff6-ba1d-9dd71873726f/documents/33dd38cd7d074180b657bf8d3caf2384_ Predicting Enzyme Property Alterations- A Machine Learning        Approach to Analyzing Single Mutations .docx"
    try:
        ir = docx_parser.parse(path)
        print("Success! IR:")
        print("Figures:", len(ir.figures))
        print("Tables:", len(ir.tables))
        print("Equations:", len(ir.equations))
    except Exception as e:
        print("Failed:", e)
        import traceback
        traceback.print_exc()

test()
