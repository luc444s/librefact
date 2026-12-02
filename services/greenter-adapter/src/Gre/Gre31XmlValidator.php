<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use DOMDocument;
use DOMElement;
use DOMXPath;

/**
 * Offline XSD and contract validation for GRE Transportista 31.
 *
 * This class never substitutes SUNAT's REST validations. It only proves the
 * local structural contract before the document is signed and sent.
 */
final class Gre31XmlValidator
{
    private const NS = [
        'cac' => 'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2',
        'cbc' => 'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2',
        'd' => 'urn:oasis:names:specification:ubl:schema:xsd:DespatchAdvice-2',
    ];

    /** @var string */
    private $xsdPath;

    public function __construct(?string $xsdPath = null)
    {
        $this->xsdPath = $xsdPath ?? dirname(__DIR__, 4)
            .'/docs/gre/evidence/schema/maindoc/UBL-DespatchAdvice-2.1.xsd';
    }

    /**
     * @return array<int, array{code:string,field:string,message:string}>
     */
    public function validate(string $xml): array
    {
        $problems = [];
        $document = new DOMDocument();
        if (@$document->loadXML($xml) !== true) {
            return [['code' => 'XML_MALFORMED', 'field' => '-', 'message' => 'El XML no está bien formado.']];
        }

        if (!is_file($this->xsdPath)) {
            $problems[] = ['code' => 'XSD_NOT_FOUND', 'field' => '-', 'message' => 'No se encontró el XSD oficial local.'];
        } else {
            libxml_clear_errors();
            $previous = libxml_use_internal_errors(true);
            $valid = @$document->schemaValidate($this->xsdPath);
            $errors = $this->errors($document);
            libxml_use_internal_errors($previous);
            if ($valid !== true) {
                $problems[] = [
                    'code' => 'XSD_INVALID',
                    'field' => '-',
                    'message' => 'El XML no valida contra el XSD oficial: '.implode(' | ', array_slice($errors, 0, 3)),
                ];
            }
        }

        return array_merge($problems, $this->contract($document));
    }

    public function assertValid(string $xml): void
    {
        $problems = $this->validate($xml);
        if ($problems === []) {
            return;
        }
        $first = $problems[0];
        throw new \RuntimeException($first['code'].': '.$first['message']);
    }

    /**
     * @return string[]
     */
    private function errors(DOMDocument $document): array
    {
        $messages = [];
        foreach (libxml_get_errors() as $error) {
            $messages[] = trim($error->message);
        }
        libxml_clear_errors();

        return $messages;
    }

    /**
     * @return array<int, array{code:string,field:string,message:string}>
     */
    private function contract(DOMDocument $document): array
    {
        $xpath = new DOMXPath($document);
        foreach (self::NS as $prefix => $uri) {
            $xpath->registerNamespace($prefix, $uri);
        }
        $problems = [];
        $fail = static function (string $code, string $field, string $message) use (&$problems): void {
            $problems[] = ['code' => $code, 'field' => $field, 'message' => $message];
        };

        if ($this->text($xpath, '//cbc:DespatchAdviceTypeCode') !== '31') {
            $fail('INVALID_DOCUMENT_TYPE', '6', 'DespatchAdviceTypeCode debe ser 31.');
        }
        $supplier = $this->first($xpath, '//cac:DespatchSupplierParty/cac:Party');
        if ($supplier === null || $this->text($xpath, './cac:PartyIdentification/cbc:ID', $supplier, true) !== '6') {
            $fail('INVALID_CARRIER', '8', 'El transportista requiere RUC con schemeID=6.');
        }

        $remitente = $this->first($xpath, '//cac:Shipment/cac:Delivery/cac:Despatch/cac:DespatchParty');
        if ($remitente === null) {
            $fail('MISSING_REMITENTE', '16/17', 'Falta DespatchParty con el remitente.');
        } else {
            if ($this->text($xpath, './cac:PartyIdentification/cbc:ID', $remitente, true) !== '6') {
                $fail('INVALID_REMITENTE', '16', 'El remitente requiere document schemeID=6.');
            }
            if ($this->text($xpath, './cac:PartyLegalEntity/cbc:RegistrationName', $remitente) === '') {
                $fail('MISSING_REMITENTE_NAME', '17', 'Falta la razón social del remitente.');
            }
        }

        if ($this->first($xpath, '//cac:DeliveryCustomerParty/cac:Party') === null) {
            $fail('MISSING_RECIPIENT', '18', 'Falta DeliveryCustomerParty.');
        }
        if ($this->text($xpath, '//cac:Shipment/cbc:ID') !== 'SUNAT_Envio') {
            $fail('INVALID_SHIPMENT_ID', '49', 'Shipment/cbc:ID debe ser SUNAT_Envio.');
        }

        $vehicles = $xpath->query('//cac:TransportHandlingUnit/cac:TransportEquipment') ?: [];
        if ($vehicles->length === 0) {
            $fail('MISSING_VEHICLE', '35', 'Falta el vehículo principal.');
        }
        foreach ($vehicles as $vehicle) {
            $plate = $this->text($xpath, './cbc:ID', $vehicle);
            if (preg_match('/^[A-Z0-9]{6,8}$/', $plate) !== 1) {
                $fail('INVALID_PLATE', '35/38', 'Placa inválida: '.$plate);
            }
        }
        if (($xpath->query('//cac:AttachedTransportEquipment') ?: new \DOMNodeList())->length > 2) {
            $fail('TOO_MANY_SECONDARY_VEHICLES', '38', 'Máximo dos vehículos secundarios.');
        }

        $drivers = $xpath->query('//cac:Shipment/cac:ShipmentStage/cac:DriverPerson') ?: [];
        $principals = 0;
        foreach ($drivers as $driver) {
            if ($this->text($xpath, './cbc:JobTitle', $driver) === 'Principal') {
                $principals++;
            }
            if ($this->text($xpath, './cbc:FirstName', $driver) === ''
                || $this->text($xpath, './cbc:FamilyName', $driver) === '') {
                $fail('INVALID_DRIVER', '43/47', 'Conductor sin nombres o apellidos.');
            }
            if (preg_match('/^[A-Z0-9]{9,10}$/', $this->text($xpath, './cac:IdentityDocumentReference/cbc:ID', $driver)) !== 1) {
                $fail('INVALID_LICENSE', '44/48', 'Licencia de conducir inválida.');
            }
        }
        if ($principals !== 1) {
            $fail('INVALID_PRINCIPAL_DRIVER', '41', 'Debe existir exactamente un conductor principal.');
        }

        $issue = $this->text($xpath, '//cbc:IssueDate');
        $start = $this->text($xpath, '//cac:Shipment/cac:ShipmentStage/cac:TransitPeriod/cbc:StartDate');
        if ($issue === '' || $start === '') {
            $fail('MISSING_START_DATE', '50', 'Falta fecha de emisión o de traslado.');
        } elseif ($start < $issue) {
            $fail('INVALID_START_DATE', '50', 'La fecha de traslado es anterior a la emisión.');
        }

        $weight = $this->first($xpath, '//cac:Shipment/cbc:GrossWeightMeasure');
        if ($weight === null || (float) $weight->textContent <= 0) {
            $fail('INVALID_WEIGHT', '52', 'El peso bruto debe ser positivo.');
        } elseif (!in_array($weight->getAttribute('unitCode'), ['KGM', 'TNE'], true)) {
            $fail('INVALID_WEIGHT_UNIT', '52', 'La unidad de peso debe ser KGM o TNE.');
        }

        $indicators = [];
        foreach ($xpath->query('//cac:Shipment/cbc:SpecialInstructions') ?: [] as $node) {
            $indicators[] = trim($node->textContent);
        }
        foreach ($indicators as $indicator) {
            if (strpos($indicator, 'SUNAT_') === 0 && !in_array($indicator, Gre31DespatchMapper::INDICATORS, true)) {
                $fail('INVALID_INDICATOR', '53-58', 'Indicador no permitido: '.$indicator);
            }
        }
        if (count($indicators) !== count(array_unique($indicators))) {
            $fail('DUPLICATE_INDICATOR', '53-58', 'No se permite repetir indicadores.');
        }

        $subcontract = in_array('SUNAT_Envio_IndicadorTrasporteSubcontratado', $indicators, true);
        $consignment = $this->first($xpath, '//cac:Shipment/cac:Consignment');
        if ($subcontract) {
            if ($consignment === null) {
                $fail('MISSING_SUBCONTRACTOR', '60', 'Falta Consignment para el subcontratador.');
            } else {
                if ($this->text($xpath, './cbc:ID', $consignment) !== 'SUNAT_Envio') {
                    $fail('INVALID_SUBCONTRACTOR', '60', 'Consignment/cbc:ID debe ser SUNAT_Envio.');
                }
                $operator = $this->first($xpath, './cac:LogisticsOperatorParty', $consignment);
                if ($operator === null || $this->text($xpath, './cac:PartyLegalEntity/cbc:RegistrationName', $operator) === '') {
                    $fail('MISSING_SUBCONTRACTOR_NAME', '61', 'Falta la razón social del subcontratador.');
                }
            }
        }

        $payer = false;
        foreach ($indicators as $indicator) {
            if (strpos($indicator, 'SUNAT_Envio_IndicadorPagadorFlete_') === 0) {
                $payer = true;
            }
        }
        if ($payer && $this->first($xpath, '//cac:OriginatorCustomerParty/cac:Party') === null) {
            $fail('MISSING_PAYER', '62/63', 'Falta OriginatorCustomerParty para el pagador del flete.');
        }

        $needsAnnotation = false;
        foreach ($xpath->query('//cac:AdditionalDocumentReference') ?: [] as $node) {
            $type = $this->text($xpath, './cbc:DocumentTypeCode', $node);
            $id = $this->text($xpath, './cbc:ID', $node);
            if (in_array($type, ['09', '82'], true)) {
                $needsAnnotation = true;
            }
            if (in_array('SUNAT_Envio_IndicadorTrasladoTotal', $indicators, true)
                && in_array($type, ['03', '12', '48'], true)) {
                $needsAnnotation = true;
            }
            if (in_array('SUNAT_Envio_IndicadorTrasladoTotal', $indicators, true)
                && in_array($type, ['01', '04'], true) && preg_match('/^\d/', $id) === 1) {
                $needsAnnotation = true;
            }
        }
        if ($needsAnnotation) {
            $found = false;
            foreach ($xpath->query('//cac:DespatchLine') ?: [] as $line) {
                if ($this->text($xpath, './cbc:ID', $line) === '0'
                    && mb_strlen(trim($this->text($xpath, './cac:Item/cbc:Description', $line))) >= 3) {
                    $found = true;
                }
            }
            if (!$found) {
                $fail('MISSING_ANNOTATION', '51', 'Falta la línea de anotación DespatchLine/ID=0.');
            }
        }

        return $problems;
    }

    private function first(DOMXPath $xpath, string $query, ?DOMElement $context = null): ?DOMElement
    {
        $nodes = $xpath->query($query, $context);
        $node = $nodes !== false ? $nodes->item(0) : null;

        return $node instanceof DOMElement ? $node : null;
    }

    private function text(DOMXPath $xpath, string $query, ?DOMElement $context = null, bool $scheme = false): string
    {
        $node = $this->first($xpath, $query, $context);
        if ($node === null) {
            return '';
        }

        return $scheme ? $node->getAttribute('schemeID') : trim($node->textContent);
    }
}
