<?php
declare(strict_types=1);
namespace Librefact\GreenterAdapter\CreditNote;

use Greenter\Xml\Builder\NoteBuilder;
use Librefact\GreenterAdapter\Domain\EmitDocumentRequest;

final class CreditNoteXmlGenerator
{
    /** @param array<string,mixed> $reference */
    public function generate(EmitDocumentRequest $request, array $reference): string
    {
        return (new NoteBuilder())->build((new CreditNoteMapper())->map($request, $reference)) ?? '';
    }
}
