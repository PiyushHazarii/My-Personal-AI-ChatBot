# ============================================================
# DOCUMENT LOADER & STRUCTURED CHUNKING
# ============================================================

import re
from pathlib import Path
from pypdf import PdfReader
from docx import Document


# ------------------------------------------------------------
# 1. File Readers (PDF, DOCX, TXT)
# ------------------------------------------------------------
def read_pdf(file_path):
    """Extract text from a PDF file."""
    reader = PdfReader(file_path)
    text = ""
    for page in reader.pages:
        page_text = page.extract_text()
        if page_text:
            text += page_text + "\n"
    return text


def read_docx(file_path):
    """Extract text from a Word (.docx) file."""
    document = Document(file_path)
    text = ""
    for paragraph in document.paragraphs:
        if paragraph.text.strip():
            text += paragraph.text + "\n"

    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text.strip():
                    text += cell.text + "\n"
    return text


def read_txt(file_path):
    """Read content from a text file."""
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


# ------------------------------------------------------------
# 2. Text Cleaning
# ------------------------------------------------------------
def clean_text(text):
    """Remove redundant spaces and normalize empty lines."""
    lines = [line.strip() for line in text.split("\n")]
    cleaned_lines = []
    for line in lines:
        if line:
            cleaned_lines.append(line)
        elif cleaned_lines and cleaned_lines[-1] != "":
            cleaned_lines.append("")
    return "\n".join(cleaned_lines).strip()


def merge_wrapped_bullets(lines):
    """
    Join lines that wrapped from a PDF bullet point (starting with lowercase)
    back onto the previous bullet line.
    """
    merged = []
    for line in lines:
        if merged and merged[-1].startswith("•") and not line.startswith("•") and line[0].islower():
            merged[-1] = f"{merged[-1]} {line}"
        else:
            merged.append(line)
    return merged


# ------------------------------------------------------------
# 3. Certificate Chunking (10th & 12th Marksheet TXT)
#    Strategy: Single structured chunk
# ------------------------------------------------------------
def chunk_certificate(text):
    """Keep the entire marksheet/certificate as one structured chunk."""
    return [{
        "text": text,
        "chunk_type": "single_structured_chunk"
    }]


# ------------------------------------------------------------
# 4. Resume Chunking (Resume PDF)
#    Strategy: Section-based + Category-based (Skills)
#              + Experience-based (Work) + Project-based (Projects)
# ------------------------------------------------------------
RESUME_HEADINGS = {
    "education": "Education",
    "technical skills": "Technical Skills",
    "skills": "Skills",
    "experience": "Experience",
    "work experience": "Work Experience",
    "projects": "Projects",
    "certificates": "Certificates",
    "certifications": "Certifications",
}


def chunk_skills_by_category(lines):
    """Category-based chunking: one chunk per skill category."""
    chunks = []
    for line in merge_wrapped_bullets(lines):
        clean_line = line.lstrip("•- ").strip()
        if not clean_line:
            continue
        category = clean_line.split(":", 1)[0].strip() if ":" in clean_line else "General"
        chunks.append({
            "text": f"Technical Skills - {category}:\n{clean_line}",
            "chunk_type": "category_based"
        })
    return chunks


def chunk_experience_by_role(lines):
    """Experience-based chunking: one chunk per job/internship entry."""
    merged = merge_wrapped_bullets(lines)
    entries = []
    current_entry = []

    for line in merged:
        # A non-bullet line starts a new experience entry
        if not line.startswith("•") and current_entry:
            entries.append(current_entry)
            current_entry = [line]
        else:
            current_entry.append(line)

    if current_entry:
        entries.append(current_entry)

    return [{
        "text": "Work Experience:\n" + "\n".join(entry),
        "chunk_type": "experience_based"
    } for entry in entries]


def chunk_projects_individually(lines):
    """Project-based chunking: one chunk per project."""
    merged = merge_wrapped_bullets(lines)
    projects = []
    current_project = []

    for line in merged:
        # A non-bullet line starts a new project
        if not line.startswith("•") and current_project:
            projects.append(current_project)
            current_project = [line]
        else:
            current_project.append(line)

    if current_project:
        projects.append(current_project)

    return [{
        "text": "Project:\n" + "\n".join(project),
        "chunk_type": "project_based"
    } for project in projects]


def chunk_resume(text):
    """Split resume into sections, then apply specialized chunking per section."""
    sections = []
    current_heading = "Profile & Contact"
    current_lines = []

    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue

        heading_key = line.lower()
        if heading_key in RESUME_HEADINGS:
            if current_lines:
                sections.append((current_heading, current_lines))
            current_heading = RESUME_HEADINGS[heading_key]
            current_lines = []
        else:
            current_lines.append(line)

    if current_lines:
        sections.append((current_heading, current_lines))

    chunks = []
    for heading, lines in sections:
        lower_heading = heading.lower()
        if "skill" in lower_heading:
            chunks.extend(chunk_skills_by_category(lines))
        elif "experience" in lower_heading:
            chunks.extend(chunk_experience_by_role(lines))
        elif "project" in lower_heading:
            chunks.extend(chunk_projects_individually(lines))
        else:
            chunks.append({
                "text": f"{heading}:\n" + "\n".join(lines),
                "chunk_type": "section_based"
            })

    return chunks


# ------------------------------------------------------------
# 5. GitHub Portfolio Chunking (GitHub Portfolio TXT)
#    Strategy: Heading + semantic chunking
# ------------------------------------------------------------
def chunk_github_portfolio(text, max_chunk_size=900):
    """
    Split GitHub portfolio by major '====' headings, then semantically by
    subheadings and paragraphs while keeping the section heading in every chunk.
    """
    # Split on separator lines like "======================================================================"
    raw_blocks = re.split(r"\n={10,}\n", text)
    sections = []

    # Pair each heading block with its body block
    i = 0
    while i < len(raw_blocks):
        block = raw_blocks[i].strip()
        if not block:
            i += 1
            continue

        # Check if this block is a numbered section title (e.g., "2. HIGHEST-PRIORITY PROJECT: JOBFIT AI")
        if re.match(r"^\d+\.\s+[A-Z0-9\s:,\-&/]+$", block) and i + 1 < len(raw_blocks):
            heading = block
            body = raw_blocks[i + 1].strip()
            sections.append((heading, body))
            i += 2
        else:
            sections.append(("GITHUB PORTFOLIO OVERVIEW & RULES", block))
            i += 1

    chunks = []
    for heading, body in sections:
        if not body:
            continue

        # If the whole section fits in one chunk, keep it together
        full_section = f"{heading}\n\n{body}"
        if len(full_section) <= max_chunk_size:
            chunks.append({
                "text": full_section,
                "chunk_type": "heading_semantic"
            })
            continue

        # Otherwise split semantically by paragraphs, keeping the heading on every chunk
        paragraphs = [p.strip() for p in body.split("\n\n") if p.strip()]
        current_text = heading

        for para in paragraphs:
            if len(current_text) + len(para) + 2 <= max_chunk_size:
                current_text = f"{current_text}\n\n{para}"
            else:
                if current_text != heading:
                    chunks.append({
                        "text": current_text,
                        "chunk_type": "heading_semantic"
                    })
                current_text = f"{heading}\n\n{para}"

        if current_text != heading:
            chunks.append({
                "text": current_text,
                "chunk_type": "heading_semantic"
            })

    return chunks


# ------------------------------------------------------------
# 6. Generic Fallback Chunker (for any other document)
# ------------------------------------------------------------
def split_into_chunks(text, chunk_size=600, overlap=100):
    """Simple paragraph-based overlapping chunker for generic files."""
    paragraphs = text.split("\n\n")
    chunks = []
    current_chunk = ""

    for paragraph in paragraphs:
        paragraph = paragraph.strip()
        if not paragraph:
            continue

        if len(current_chunk) + len(paragraph) + 2 <= chunk_size:
            current_chunk = f"{current_chunk}\n\n{paragraph}".strip()
        else:
            if current_chunk:
                chunks.append(current_chunk)
            if chunks and overlap > 0:
                prev_words = chunks[-1].split()
                overlap_prefix = " ".join(prev_words[-15:])
                current_chunk = f"{overlap_prefix}\n\n{paragraph}".strip()
            else:
                current_chunk = paragraph

    if current_chunk:
        chunks.append(current_chunk)

    return [{"text": c, "chunk_type": "generic"} for c in chunks]


# ------------------------------------------------------------
# 7. Document-Type Router & Folder Loader
# ------------------------------------------------------------
def chunk_document(filename, text):
    """Choose the right chunking strategy based on the document name."""
    name = filename.lower()

    if "10th" in name or "12th" in name or "marksheet" in name or "certificate" in name:
        return chunk_certificate(text)
    elif "resume" in name:
        return chunk_resume(text)
    elif "github" in name or "portfolio" in name:
        return chunk_github_portfolio(text)
    else:
        return split_into_chunks(text)


def load_all_documents(folder_path):
    """
    Read all documents (.pdf, .txt, .docx) from data directory,
    apply document-specific chunking, and attach metadata.
    """
    all_chunks = []
    folder = Path(folder_path)
    chunk_id = 1

    for file_path in sorted(folder.iterdir()):
        if not file_path.is_file():
            continue

        filename = file_path.name
        ext = file_path.suffix.lower()

        if ext == ".pdf":
            raw_text = read_pdf(str(file_path))
        elif ext == ".docx":
            raw_text = read_docx(str(file_path))
        elif ext == ".txt":
            raw_text = read_txt(str(file_path))
        else:
            continue

        text = clean_text(raw_text)
        if not text:
            continue

        chunks = chunk_document(filename, text)

        for chunk in chunks:
            all_chunks.append({
                "id": chunk_id,
                "text": chunk["text"],
                "source": filename,
                "chunk_type": chunk["chunk_type"],
            })
            chunk_id += 1

    return all_chunks
