use std::collections::HashMap;

use crate::model::{document_type_label, SearchQuery};

pub const MAX_TOTAL_INTEGER_DIGITS: usize = 12;

fn is_ascii_digits(value: &str) -> bool {
    !value.is_empty() && value.bytes().all(|byte| byte.is_ascii_digit())
}

fn is_ascii_alphanumeric(value: &str) -> bool {
    !value.is_empty() && value.bytes().all(|byte| byte.is_ascii_alphanumeric())
}

pub fn parse_total_cents(raw: &str) -> Result<i64, &'static str> {
    if raw.is_empty() {
        return Err("El total es obligatorio");
    }
    let mut parts = raw.split('.');
    let integer_part = parts.next().unwrap_or("");
    let fraction_part = parts.next();
    if parts.next().is_some() {
        return Err("El total debe tener hasta 2 decimales");
    }
    if !is_ascii_digits(integer_part) {
        return Err("El total debe ser un decimal positivo");
    }
    if integer_part.len() > MAX_TOTAL_INTEGER_DIGITS {
        return Err("El total excede el máximo permitido");
    }
    let fraction = match fraction_part {
        None => 0_i64,
        Some(value) => {
            if !is_ascii_digits(value) || value.len() > 2 {
                return Err("El total debe tener hasta 2 decimales");
            }
            let mut digits = value.to_string();
            while digits.len() < 2 {
                digits.push('0');
            }
            digits
                .parse::<i64>()
                .map_err(|_| "El total debe tener hasta 2 decimales")?
        }
    };
    let integer = integer_part
        .parse::<i64>()
        .map_err(|_| "El total excede el máximo permitido")?;
    let cents = integer
        .checked_mul(100)
        .and_then(|value| value.checked_add(fraction))
        .ok_or("El total excede el máximo permitido")?;
    if cents <= 0 {
        return Err("El total debe ser mayor a cero");
    }
    Ok(cents)
}

pub fn validate_search_params(
    params: &HashMap<String, String>,
) -> Result<SearchQuery, String> {
    let ruc = params
        .get("ruc")
        .map(String::as_str)
        .ok_or_else(|| "El RUC es obligatorio".to_string())?;
    if ruc.len() != 11 || !is_ascii_digits(ruc) {
        return Err("El RUC debe tener exactamente 11 dígitos numéricos".to_string());
    }

    let document_type = params
        .get("tipo")
        .map(String::as_str)
        .ok_or_else(|| "El tipo de comprobante es obligatorio".to_string())?;
    let document_type_label = document_type_label(document_type)
        .ok_or_else(|| "El tipo de comprobante no es válido".to_string())?;

    let serie_raw = params
        .get("serie")
        .map(String::as_str)
        .ok_or_else(|| "La serie es obligatoria".to_string())?;
    if serie_raw.len() != 4 || !is_ascii_alphanumeric(serie_raw) {
        return Err("La serie debe tener 4 caracteres alfanuméricos".to_string());
    }
    let series = serie_raw.to_ascii_uppercase();

    let numero_raw = params
        .get("numero")
        .map(String::as_str)
        .ok_or_else(|| "El número es obligatorio".to_string())?;
    if !is_ascii_digits(numero_raw) || numero_raw.len() > 8 {
        return Err("El número debe ser un entero positivo de hasta 8 dígitos".to_string());
    }
    let number = numero_raw
        .parse::<i32>()
        .map_err(|_| "El número debe ser un entero positivo de hasta 8 dígitos".to_string())?;
    if number <= 0 {
        return Err("El número debe ser un entero positivo de hasta 8 dígitos".to_string());
    }

    let total_raw = params
        .get("total")
        .map(String::as_str)
        .ok_or_else(|| "El total es obligatorio".to_string())?;
    let total_cents = parse_total_cents(total_raw).map_err(str::to_string)?;

    Ok(SearchQuery {
        ruc: ruc.to_string(),
        document_type: document_type.to_string(),
        document_type_label,
        series,
        number,
        total_cents,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn params(pairs: &[(&str, &str)]) -> HashMap<String, String> {
        pairs
            .iter()
            .map(|(key, value)| (key.to_string(), value.to_string()))
            .collect()
    }

    fn valid() -> HashMap<String, String> {
        params(&[
            ("ruc", "20608856197"),
            ("tipo", "01"),
            ("serie", "f001"),
            ("numero", "123"),
            ("total", "118.00"),
        ])
    }

    #[test]
    fn accepts_valid_query_and_normalizes_series() {
        let query = validate_search_params(&valid()).unwrap();
        assert_eq!(query.ruc, "20608856197");
        assert_eq!(query.document_type, "01");
        assert_eq!(query.document_type_label, "Factura");
        assert_eq!(query.series, "F001");
        assert_eq!(query.number, 123);
        assert_eq!(query.total_cents, 11800);
        assert_eq!(query.total_string(), "118.00");
    }

    #[test]
    fn accepts_all_types_and_total_precision() {
        for (code, label) in [
            ("01", "Factura"),
            ("03", "Boleta"),
            ("07", "Nota de crédito"),
            ("08", "Nota de débito"),
        ] {
            let mut input = valid();
            input.insert("tipo".into(), code.into());
            let query = validate_search_params(&input).unwrap();
            assert_eq!(query.document_type_label, label);
        }
        for (raw, cents) in [("1", 100), ("1.5", 150), ("0.01", 1), ("118.25", 11825)] {
            let mut input = valid();
            input.insert("total".into(), raw.into());
            assert_eq!(validate_search_params(&input).unwrap().total_cents, cents);
        }
    }

    #[test]
    fn rejects_invalid_fields() {
        let invalid_cases: Vec<(&str, &str)> = vec![
            ("ruc", "123"),
            ("ruc", "2060885619a"),
            ("ruc", "206088561970"),
            ("tipo", "02"),
            ("serie", "F01"),
            ("serie", "F0-1"),
            ("numero", "0"),
            ("numero", "-1"),
            ("numero", "123456789"),
            ("numero", "12a"),
            ("total", "0"),
            ("total", "-1"),
            ("total", "1.234"),
            ("total", "1,00"),
            ("total", "abc"),
        ];
        for (field, value) in invalid_cases {
            let mut input = valid();
            input.insert(field.into(), value.into());
            assert!(
                validate_search_params(&input).is_err(),
                "{field}={value} should be rejected"
            );
        }
        for missing in ["ruc", "tipo", "serie", "numero", "total"] {
            let mut input = valid();
            input.remove(missing);
            assert!(validate_search_params(&input).is_err());
        }
    }
}
