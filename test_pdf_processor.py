
import fitz

from modules.pdf_processor import (
    extract_text_from_pdf,
    get_pdf_information,
    split_text_into_chunks,
    retrieve_relevant_chunks
)


# ==========================================
# 1. CREATE SAMPLE LABORATORY PDF
# ==========================================

pdf_name = "sample_lab_manual.pdf"

doc = fitz.open()

experiments = [
    "Experiment 1: Introduction to Python\n\nPython is a high-level programming language. It is simple, readable and widely used in software development, artificial intelligence and data science.",

    "Experiment 2: Variables and Data Types\n\nVariables are used to store data in Python. Common data types include integer, float, string and boolean. Python automatically identifies variable types.",

    "Experiment 3: Conditional Statements\n\nConditional statements are used for decision making. Python supports if, elif and else statements to execute code based on conditions.",

    "Experiment 4: Loops\n\nLoops are used to execute a block of code repeatedly. Python provides for loops and while loops to perform repetitive tasks.",

    "Experiment 5: Functions\n\nFunctions are reusable blocks of code. In Python, functions are defined using the def keyword. They improve code reusability and organization."
]

for experiment in experiments:

    page = doc.new_page()

    page.insert_text(
        (50, 80),
        experiment,
        fontsize=12
    )

doc.save(pdf_name)
doc.close()

print("Sample PDF created successfully!")


# ==========================================
# 2. GET PDF INFORMATION
# ==========================================

with open(pdf_name, "rb") as pdf_file:

    pdf_info = get_pdf_information(pdf_file)

print("\nPDF INFORMATION:")
print(pdf_info)


# ==========================================
# 3. EXTRACT PDF TEXT
# ==========================================

with open(pdf_name, "rb") as pdf_file:

    extracted_text = extract_text_from_pdf(pdf_file)

print("\nEXTRACTED PDF TEXT:")
print(extracted_text)


# ==========================================
# 4. SPLIT TEXT INTO CHUNKS
# ==========================================

chunks = split_text_into_chunks(
    extracted_text,
    chunk_size=500,
    overlap=100
)

print("\nTOTAL CHUNKS:", len(chunks))

for index, chunk in enumerate(chunks, start=1):

    print(f"\nCHUNK {index}:")
    print(chunk)


# ==========================================
# 5. RETRIEVE RELEVANT CONTENT
# ==========================================

query = "Python variables and data types"

results = retrieve_relevant_chunks(
    chunks,
    query,
    top_k=3
)

print("\nRELEVANT CONTENT:")

for index, result in enumerate(results, start=1):

    print(f"\nRESULT {index}:")
    print(result)


# ==========================================
# 6. FINAL STATUS
# ==========================================

print("\n================================")
print("VIVAVOICE PDF TESTING COMPLETED")
print("================================")
