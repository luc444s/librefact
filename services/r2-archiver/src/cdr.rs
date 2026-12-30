use std::io::{Cursor, Read};

use thiserror::Error;
use zip::ZipArchive;

const MAX_CDR_XML_BYTES: u64 = 50 * 1024 * 1024;

#[derive(Debug, Error, PartialEq, Eq)]
pub enum CdrError {
    #[error("ZIP CDR invalido")]
    InvalidZip,
    #[error("ZIP CDR sin XML")]
    MissingXml,
    #[error("ZIP CDR con multiples XML ambiguos")]
    AmbiguousXml,
    #[error("XML CDR invalido")]
    InvalidXml,
    #[error("XML CDR demasiado grande")]
    TooLarge,
}

/// Validates basic well-formed XML and returns byte-for-byte preservation.
pub fn validate_basic_xml(bytes: &[u8]) -> Result<(), CdrError> {
    if bytes.is_empty() || bytes.len() as u64 > MAX_CDR_XML_BYTES {
        return Err(if bytes.is_empty() {
            CdrError::InvalidXml
        } else {
            CdrError::TooLarge
        });
    }
    let text = std::str::from_utf8(bytes).map_err(|_| CdrError::InvalidXml)?;
    if text.contains('\0') {
        return Err(CdrError::InvalidXml);
    }
    roxmltree::Document::parse(text).map_err(|_| CdrError::InvalidXml)?;
    Ok(())
}

/// Extracts one CDR XML from a SUNAT ZIP without reformatting its bytes.
/// Prefers `R-*.xml`; otherwise accepts the single `.xml` entry.
pub fn extract_cdr_xml(zip_bytes: &[u8]) -> Result<Vec<u8>, CdrError> {
    let cursor = Cursor::new(zip_bytes);
    let mut archive = ZipArchive::new(cursor).map_err(|_| CdrError::InvalidZip)?;
    let mut xml_names: Vec<String> = Vec::new();
    for index in 0..archive.len() {
        let entry = archive.by_index(index).map_err(|_| CdrError::InvalidZip)?;
        if entry.is_dir() {
            continue;
        }
        let name = entry.name().to_string();
        if name.to_ascii_lowercase().ends_with(".xml") {
            xml_names.push(name);
        }
    }
    if xml_names.is_empty() {
        return Err(CdrError::MissingXml);
    }
    let basename = |name: &str| {
        name.rsplit('/')
            .next()
            .unwrap_or(name)
            .to_string()
    };
    let r_names: Vec<String> = xml_names
        .iter()
        .filter(|name| basename(name).starts_with("R-"))
        .cloned()
        .collect();
    let selected = if let Some(name) = r_names.first() {
        name.clone()
    } else if xml_names.len() == 1 {
        xml_names[0].clone()
    } else {
        return Err(CdrError::AmbiguousXml);
    };
    let mut entry = archive
        .by_name(&selected)
        .map_err(|_| CdrError::InvalidZip)?;
    if entry.size() > MAX_CDR_XML_BYTES {
        return Err(CdrError::TooLarge);
    }
    let mut bytes = Vec::with_capacity(entry.size() as usize);
    entry
        .by_ref()
        .take(MAX_CDR_XML_BYTES + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| CdrError::InvalidZip)?;
    if bytes.len() as u64 > MAX_CDR_XML_BYTES {
        return Err(CdrError::TooLarge);
    }
    validate_basic_xml(&bytes)?;
    Ok(bytes)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use zip::write::SimpleFileOptions;

    fn make_zip(entries: &[(&str, &[u8])]) -> Vec<u8> {
        let mut cursor = Cursor::new(Vec::new());
        {
            let mut writer = zip::ZipWriter::new(&mut cursor);
            let options = SimpleFileOptions::default();
            for (name, content) in entries {
                writer.start_file(*name, options).unwrap();
                writer.write_all(content).unwrap();
            }
            writer.finish().unwrap();
        }
        cursor.into_inner()
    }

    const CDR_XML: &[u8] =
        b"<?xml version=\"1.0\" encoding=\"UTF-8\"?><ApplicationResponse><ResponseCode>0</ResponseCode></ApplicationResponse>";

    #[test]
    fn extracts_r_xml_preferentially_byte_for_byte() {
        let zip = make_zip(&[
            ("other.xml", b"<Other/>"),
            ("R-20608856197-01-F001-123.xml", CDR_XML),
        ]);
        let extracted = extract_cdr_xml(&zip).unwrap();
        assert_eq!(extracted, CDR_XML);
    }

    #[test]
    fn accepts_single_non_r_xml_as_fallback() {
        let zip = make_zip(&[("cdr.xml", CDR_XML)]);
        assert_eq!(extract_cdr_xml(&zip).unwrap(), CDR_XML);
    }

    #[test]
    fn rejects_corrupt_zip() {
        assert_eq!(extract_cdr_xml(b"PK\x03\x04broken"), Err(CdrError::InvalidZip));
    }

    #[test]
    fn rejects_zip_without_xml() {
        let zip = make_zip(&[("readme.txt", b"no xml")]);
        assert_eq!(extract_cdr_xml(&zip), Err(CdrError::MissingXml));
    }

    #[test]
    fn rejects_invalid_or_ambiguous_xml() {
        let invalid = make_zip(&[("R-1.xml", b"<ApplicationResponse>")]);
        assert_eq!(extract_cdr_xml(&invalid), Err(CdrError::InvalidXml));

        let ambiguous = make_zip(&[("a.xml", CDR_XML), ("b.xml", CDR_XML)]);
        assert_eq!(extract_cdr_xml(&ambiguous), Err(CdrError::AmbiguousXml));
    }
}
