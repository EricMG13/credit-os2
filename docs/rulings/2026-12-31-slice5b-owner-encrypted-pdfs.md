# Ruling D-S5-PDF-ENC: Owner-Only Copy-Permitted Public PDF Support

date: 2026-12-31
by: owner (amends §2 of `2026-11-29-work-pc-pdf-stack.md`)

## Decision

Amends §2 of [work-pc PDF stack](2026-11-29-work-pc-pdf-stack.md) for **local analyst-supplied issuer PDFs only** (`deploy_vii.pdf_text`, `deploy_vii.preparation`, `deploy_vii.second_reading`, `deploy_workflow.model.handoff`):

1. **Allowed:** PDFs encrypted with an empty user password (`""`) **and** ISO 32000-1 bit 5 (`0x10`, `UserAccessPermissions.EXTRACT`) copy permission set.
2. **Strictly refused (`ValueError(ENCRYPTED_PDF_ERROR)`):**
   - User-password-locked PDFs (non-empty user password; `reader.decrypt("")` falsy or PDFium password error).
   - Owner-encrypted PDFs with copy permission unset (`(perms & 0x10) == 0`).
   - Invalid or missing security metadata (fail closed):
     - In `pypdfium2`: non-`int` or `bool` `FPDF_GetSecurityHandlerRevision`, `rev <= 0` when `rev != -1`, or (when `rev > 0`) missing/`None`/`bool`/non-`int`/`<= 0` `FPDF_GetDocPermissions` or unset bit `0x10`.
     - In `pypdf`: `decrypt("")` must return `PasswordType.USER_PASSWORD` (strictly refusing `OWNER_PASSWORD`, including `user_pw=""` + `owner_pw=""`, on the `pypdf` path) with `are_permissions_valid is True` and `user_access_permissions` missing/`None`/`bool`/non-`int`/`<= 0` or unset `UserAccessPermissions.EXTRACT` refused.
   - External untrusted web-fetched PDFs (`src/deploy_workflow/research/pdf_extract.py` stays strictly refused on any `reader.is_encrypted` — unchanged).
3. **Execution order and bounded `pypdfium2` encryption fallback:**
   - `handoff._read_pypdf_cover`, `preparation.pdf_content`, `preparation.ocr_pdf_pages`, and `second_reading._dpis` keep `pypdf` **first**.
   - Only when `pypdf` raises `(DependencyError, NotImplementedError)` with `is_pypdf_encryption_error(exc)` do they fall back to bounded `pypdfium2` helpers (`extract_pdf_cover_pages`, `extract_pdf_pages_and_sizes`, `extract_pdf_page_sizes`), sharing `_PDFIUM_LOCK`, `MAX_PDF_BYTES`, `MAX_PDF_PAGES`, `MAX_PDF_TEXT_CHARS`, `_check_pdfium_encryption`, and `try...finally` closes.
   - When `preparation.pdf_content` uses the `pypdfium2` encryption fallback, `Extraction.limitations` explicitly discloses that per-page raw content-stream size and `_mostly_image` checks were unavailable.
